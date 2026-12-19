"""Client Modbus TCP dello Smart Sensor (Fase 4 della traccia).

Legge dal PLC i registri esportati e li mostra sia grezzi sia in volt; a richiesta
li registra in un CSV, che serve come evidenza delle prove nel tempo (T2, T5), e ne
disegna il grafico. Usa solo Modbus TCP e non l'ambiente di programmazione del PLC:
è ciò che il T4 chiede di verificare.

Uso:
    python client/client.py monitor <ip> [--csv file.csv]
    python client/client.py t3 <ip>
    python client/client.py t4 <ip>
    python client/client.py grafico <file.csv> [--png file.png]
    python client/client.py scada <ip>
"""

import argparse
import csv
import math
import socket
import statistics
import sys
import time
from collections import deque
from pathlib import Path

from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusIOException

PORT = 502
DEVICE_ID = 1
POLL_INTERVAL = 0.1  # pari al periodo del PLC: circa 20 punti sulla rampa di 2 s del T2
RECONNECT_INTERVAL = 3

# Holding register HR1..HR6 = %MW0..5 nel PLC. HR0 è il LED (%QW0): una copia della
# media sull'uscita fisica, non uno dei dati da esportare, quindi non si legge.
FIRST_REGISTER = 1
REGISTER_NAMES = ["last", "mean", "std", "max", "min", "test_mode"]

# Il firmware porta l'ADC da 12 a 16 bit moltiplicando per 16: il massimo è
# 4095 x 16 = 65520, non 65535. 3,3 V è il fondo scala nominale: vicino agli
# estremi l'ADC dell'ESP32 non è lineare, quindi i volt sono una stima (T1).
FULL_SCALE_RAW = 65520
FULL_SCALE_V = 3.3

# Test 3 e 4. TEST_SEQ è una copia di TestSeq in main.st: se cambia lì, va cambiata qui.
TEST_SEQ = [11000, 4000, 17000, 8000, 1000, 14000, 20000, 6000, 12000, 3000,
            18000, 9000, 15000, 2000, 7000, 19000, 5000, 13000, 10000, 16000]
TEST_MODE_REGISTER = 6  # HR6 = %MW5
SETTLE_TIME = 3  # s: la finestra di 20 campioni da 100 ms si riempie in 2 s, più un margine
# I registri sono interi arrotondati (la deviazione standard 5916,08 arriva come 5916):
# una unità assorbe l'arrotondamento, niente di più.
STATS_TOLERANCE = 1
T3_READS = 5
T3_READ_INTERVAL = 0.5  # 5 letture in 2 s: coprono un giro intero del buffer

# Test 4
PLC_PERIOD = 0.1  # s: intervallo del task di SmartSensor
# Circa 200 cicli. L'istante di una lettura è noto a meno di un ciclo, quindi l'errore
# sul periodo misurato è al massimo 1/200 = 0,5%; la tolleranza è il doppio.
T4_DURATION = 20
T4_PERIOD_TOLERANCE = 0.01
# I cicli si contano dalla posizione di LastSample in TEST_SEQ, che si ripete ogni 20
# cicli (2 s): se fra due letture passasse di più, il conteggio sarebbe ambiguo.
T4_MAX_GAP = 1.5
# Trimmer a fine corsa alto: l'ADC è saturo, quindi senza rumore e con valori esatti.
# Nell'ordine di REGISTER_NAMES: last, mean, std, max, min, test_mode.
AT_REST_HIGH = [FULL_SCALE_RAW, FULL_SCALE_RAW, 0, FULL_SCALE_RAW, FULL_SCALE_RAW, 0]

# Grafico. Ogni grandezza ha sempre lo stesso colore, in entrambi i pannelli e in tutti
# i grafici. I quattro colori restano distinguibili anche con protanopia e deuteranopia
# (verificato con una simulazione); dove il contrasto sul bianco è basso, la legenda
# dice comunque cosa è ogni linea.
COLOR_LAST = "#257de0"  # blu
COLOR_MEAN = "#f47230"  # arancione
COLOR_BAND = "#00b894"  # acqua
COLOR_STD = "#f2a600"   # giallo
# Stato della connessione nella finestra SCADA: verde e rosso, sempre con la scritta.
COLOR_OK = "#1a7f37"
COLOR_LOST = "#cf222e"
# Secondi visibili nella finestra SCADA: un gradino del T2 (2 s) e il tempo di
# girare il trimmer avanti e indietro qualche volta.
SCADA_WINDOW = 30
# Periodo di lettura e ridisegno dello SCADA. Ridisegnare la finestra costa circa
# 100 ms su un portatile, quindi i 100 ms di monitor non ci stanno; 0,25 s danno
# otto punti sulla rampa di 2 s del T2, e uno SCADA rinfresca di solito ogni
# 0,5-1 s. Il campionamento resta quello del PLC: questo è solo il ritmo del video.
SCADA_INTERVAL = 0.25
# Griglia e assi chiari e sottili, così in primo piano restano i dati.
PLOT_STYLE = {
    "font.family": "sans-serif",
    "font.sans-serif": ["Segoe UI", "DejaVu Sans"],
    "font.size": 9,
    "text.color": "#191919",
    "axes.labelcolor": "#191919",
    "axes.edgecolor": "#c2c2c2",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.color": "#e7e7e7",
    "grid.linewidth": 0.5,
    "xtick.color": "#666666",
    "ytick.color": "#666666",
    "legend.frameon": False,
}


def connect_modbus(ip, retries=3):
    """Si connette al PLC, riprovando finché non risponde.

    retries: quante volte pymodbus ripete una richiesta rimasta senza risposta, con
    3 s di attesa ogni volta; 3 è il suo valore predefinito.
    """
    while True:
        try:
            client = ModbusTcpClient(ip, port=PORT, retries=retries)
            if client.connect():
                print(f"[OK] Connesso al PLC {ip}:{PORT}")
                return client
            print(f"[ERR] Il PLC non risponde, riprovo tra {RECONNECT_INTERVAL} s")
        except Exception as e:
            print(f"[EXC] Errore di connessione: {e}")

        time.sleep(RECONNECT_INTERVAL)


def safe_read(client):
    """Legge HR1..HR6 con una sola richiesta; restituisce None se la lettura fallisce.

    Il server Modbus risponde tra un ciclo del PLC e l'altro, quindi i sei valori di
    una richiesta vengono dallo stesso ciclo: con sei letture separate si potrebbero
    mescolare, per esempio, la media di un ciclo e il massimo del precedente.
    """
    try:
        rr = client.read_holding_registers(
            address=FIRST_REGISTER, count=len(REGISTER_NAMES), device_id=DEVICE_ID
        )
        if isinstance(rr, ModbusIOException):
            raise ConnectionError("eccezione di I/O Modbus (timeout o socket chiuso)")

        if rr.isError():
            raise ValueError(f"il PLC ha risposto con un errore: {rr}")

        if len(rr.registers) < len(REGISTER_NAMES):
            raise ValueError("numero di registri errato")

        return rr.registers

    except (socket.error, ConnectionError) as e:
        print(f"[CONN ERR] {e}")
        return None

    except Exception as e:
        print(f"[GEN ERR] {e}")
        return None


def convert_to_voltage(raw_value):
    """Converte un valore grezzo (0..65520) in volt (0..3,3 V).

    Vale anche per la deviazione standard: è un'ampiezza, quindi basta il fattore di
    scala, senza offset.
    """
    return raw_value * FULL_SCALE_V / FULL_SCALE_RAW


def fmt(raw_value):
    return f"{raw_value:5d} {convert_to_voltage(raw_value):.3f} V"


def monitor(ip, csv_path=None):
    """Legge i registri ogni POLL_INTERVAL e li stampa; con csv_path li registra.

    Nel CSV vanno i valori grezzi, così come arrivano: i volt si ricavano dopo con
    convert_to_voltage, senza perdere precisione. Il tempo viene da time.monotonic,
    in secondi dalla connessione: al T2 servono intervalli, e il tempo monotono non
    salta se Windows aggiorna l'orologio. Un valore letto può essere stato calcolato
    fino a un periodo del PLC (0,1 s) prima: è la risoluzione temporale del CSV,
    sufficiente per una rampa di 2 s.
    """
    csv_file = open(csv_path, "w", newline="", encoding="utf-8") if csv_path else None
    writer = csv.writer(csv_file) if csv_file else None
    if writer:
        writer.writerow(["t_s", *REGISTER_NAMES])

    client = None
    try:
        client = connect_modbus(ip)
        t0 = time.monotonic()
        next_read = t0
        print(
            f"{'t [s]':>8} | {'Ultimo':^13} | {'Media':^13} | {'Dev.std':^13} | "
            f"{'Max':^13} | {'Min':^13} | Test"
        )

        while True:
            values = safe_read(client)

            if values is None:
                print("[WARN] Connessione persa, mi riconnetto")
                client.close()
                client = connect_modbus(ip)
                continue

            t = time.monotonic() - t0
            last, mean, std, max_value, min_value, test_mode = values
            print(
                f"{t:8.2f} | {fmt(last)} | {fmt(mean)} | {fmt(std)} | "
                f"{fmt(max_value)} | {fmt(min_value)} | {test_mode}"
            )

            if writer:
                writer.writerow([f"{t:.3f}", *values])
                # Subito su disco: se la finestra viene chiusa, le righe lette restano.
                csv_file.flush()

            # Cadenza fissa: si aspetta solo il tempo che manca alla prossima scadenza.
            # Con un semplice sleep(POLL_INTERVAL) la durata della richiesta si
            # sommerebbe al periodo: il server risponde tra un ciclo del PLC e l'altro,
            # quindi una richiesta può attendere fino a 0,1 s, e si scendeva a circa
            # 7 letture al secondo. Se si è in ritardo (per esempio dopo una
            # riconnessione) si legge subito e si riparte da adesso, senza raffiche.
            now = time.monotonic()
            next_read = max(next_read + POLL_INTERVAL, now)
            time.sleep(next_read - now)

    except KeyboardInterrupt:
        print("\nInterrotto (Ctrl+C)")

    finally:
        if client:
            client.close()
        if csv_file:
            csv_file.close()
            print(f"CSV salvato in {csv_path}")


def write_test_mode(client, value):
    rr = client.write_register(TEST_MODE_REGISTER, value, device_id=DEVICE_ID)
    if rr.isError():
        raise ValueError(f"il PLC ha rifiutato la scrittura di TestMode: {rr}")


def restore_test_mode(client):
    """Rimette TestMode a 0; se non ci riesce, avvisa invece di sollevare l'errore."""
    try:
        write_test_mode(client, 0)
        print("TestMode = 0: il sensore è tornato sull'ADC")
    except Exception as e:
        print(f"[ERR] TestMode non rimesso a 0 ({e}): "
              "scrivere 0 in HR6 prima di usare il sensore")


def expected_for_test_seq():
    """Valori attesi per TEST_SEQ.

    Li calcola statistics, in doppia precisione e con lo stesso divisore n-1 del PLC:
    un riferimento indipendente dal calcolo in REAL a 32 bit del PLC.
    """
    return {
        "media": statistics.mean(TEST_SEQ),
        "dev.std": statistics.stdev(TEST_SEQ),
        "max": max(TEST_SEQ),
        "min": min(TEST_SEQ),
    }


def t3(ip):
    """Test 3: confronta i valori del PLC con quelli attesi per TEST_SEQ.

    Le letture coprono un giro intero del buffer: la finestra contiene sempre tutta
    la sequenza, in ordine diverso, quindi i valori non devono cambiare.
    Restituisce True se il test è superato.
    """
    expected = expected_for_test_seq()
    print("Atteso: " + " | ".join(f"{k} {float(v):.2f}" for k, v in expected.items()))

    client = None
    passed = False
    try:
        client = connect_modbus(ip)
        write_test_mode(client, 1)
        print(f"TestMode = 1, attendo {SETTLE_TIME} s che la finestra si riempia")
        time.sleep(SETTLE_TIME)

        print(f"{'n':>2} | " + " | ".join(f"{k:^13}" for k in expected) + " | last  | test | esito")
        all_ok = True
        for n in range(1, T3_READS + 1):
            values = safe_read(client)
            if values is None:
                raise ConnectionError("lettura fallita")

            last, mean, std, max_value, min_value, test_mode = values
            read = {"media": mean, "dev.std": std, "max": max_value, "min": min_value}
            errors = {k: read[k] - expected[k] for k in expected}
            ok = (all(abs(e) <= STATS_TOLERANCE for e in errors.values())
                  and last in TEST_SEQ
                  and test_mode == 1)
            all_ok = all_ok and ok

            cells = " | ".join(f"{read[k]:5d} {errors[k]:+7.2f}" for k in expected)
            print(f"{n:>2} | {cells} | {last:5d} | {test_mode:^4} | {'OK' if ok else 'KO'}")
            if n < T3_READS:
                time.sleep(T3_READ_INTERVAL)

        passed = all_ok

    except KeyboardInterrupt:
        print("\nInterrotto (Ctrl+C)")

    except Exception as e:
        print(f"[ERR] {e}")

    finally:
        # Sempre, anche dopo un errore o un Ctrl+C: TestMode sta nella memoria del PLC
        # e non torna a 0 da solo, e il sensore resterebbe sulla sequenza di test.
        if client:
            restore_test_mode(client)
            client.close()

    print("ESITO T3:", "SUPERATO" if passed else "NON SUPERATO")
    return passed


def check_at_rest(client):
    """Fasi A e C del T4: confronta una lettura con AT_REST_HIGH; True se coincide.

    La tabella mostra per ogni registro l'indirizzo Modbus, la variabile del PLC,
    il valore grezzo e i volt: è l'evidenza che i registri sono accessibili e che la
    codifica è quella dichiarata. 65520 letto come intero con segno sarebbe -16.
    """
    values = safe_read(client)
    if values is None:
        raise ConnectionError("lettura fallita")

    print(f"{'HR':>2} | {'PLC':5} | {'variabile':9} | {'letto':>5} | {'volt':>7} | "
          f"{'atteso':>6} | esito")
    for i, (name, value, expected) in enumerate(zip(REGISTER_NAMES, values, AT_REST_HIGH)):
        volt = "-" if name == "test_mode" else f"{convert_to_voltage(value):.3f} V"
        print(f"{FIRST_REGISTER + i:>2} | %MW{i:<2} | {name:9} | {value:5d} | {volt:>7} | "
              f"{expected:6d} | {'OK' if value == expected else 'KO'}")
    return values == AT_REST_HIGH


def check_sequence(client, expected):
    """Fase B del T4: legge per T4_DURATION con TestMode = 1; True se tutto torna.

    Ogni lettura deve dare le statistiche di TEST_SEQ: i quattro valori sono diversi
    fra loro, quindi uno scambio di registri si vedrebbe. I valori di TEST_SEQ sono
    tutti distinti, quindi la posizione di LastSample dice in che punto del giro è il
    PLC: fra due letture sono passati (nuova - vecchia) mod 20 cicli, 0 se cadono
    nello stesso ciclo, 2 se il client ne ha saltato uno. Il periodo è il tempo fra
    la prima e l'ultima lettura diviso i cicli contati. Il firmware fissa le scadenze
    dei cicli (last_run += scan_cycle), quindi i ritardi non si sommano e il periodo
    medio deve essere proprio quello del task.
    """
    print(f"Leggo per {T4_DURATION} s; stampo solo le letture fuori norma")
    steps = {}  # cicli del PLC fra due letture consecutive -> quante volte
    reads = bad = cycles = 0
    max_gap = 0.0
    first_t = prev_t = prev_index = None
    # perf_counter: monotono come monitor, ma su Windows più fine di time.monotonic,
    # che avanza a passi di circa 16 ms.
    start = next_read = time.perf_counter()
    while next_read - start < T4_DURATION:
        values = safe_read(client)
        if values is None:
            raise ConnectionError("lettura fallita")
        t = time.perf_counter()
        reads += 1

        last, test_mode = values[0], values[5]
        read = dict(zip(expected, values[1:5]))  # media, dev.std, max, min
        if not (all(abs(read[k] - expected[k]) <= STATS_TOLERANCE for k in expected)
                and last in TEST_SEQ and test_mode == 1):
            bad += 1
            print(f"[KO] lettura {reads}: {dict(zip(REGISTER_NAMES, values))}")

        if last in TEST_SEQ:
            index = TEST_SEQ.index(last)
            if prev_t is None:
                first_t = t
            else:
                max_gap = max(max_gap, t - prev_t)
                step = (index - prev_index) % len(TEST_SEQ)
                steps[step] = steps.get(step, 0) + 1
                cycles += step
            prev_t, prev_index = t, index

        # Stessa cadenza fissa di monitor.
        now = time.perf_counter()
        next_read = max(next_read + POLL_INTERVAL, now)
        time.sleep(next_read - now)

    if cycles == 0:
        print("[KO] Nessun ciclo contato: LastSample non cambia")
        return False

    elapsed = prev_t - first_t
    period = elapsed / cycles
    gap_ok = max_gap <= T4_MAX_GAP
    period_ok = abs(period - PLC_PERIOD) <= PLC_PERIOD * T4_PERIOD_TOLERANCE
    print(f"Letture: {reads}, fuori norma: {bad}")
    print("Cicli fra due letture: "
          + " | ".join(f"{k} per {v} volte" for k, v in sorted(steps.items())))
    print(f"Intervallo massimo fra due letture: {max_gap:.3f} s "
          f"(limite {T4_MAX_GAP} s) {'OK' if gap_ok else 'KO'}")
    print(f"Periodo: {cycles} cicli in {elapsed:.3f} s = {period * 1000:.2f} ms "
          f"(atteso {PLC_PERIOD * 1000:.0f} ms ±{T4_PERIOD_TOLERANCE:.0%}) "
          f"{'OK' if period_ok else 'KO'}")
    return bad == 0 and gap_ok and period_ok


def t4(ip):
    """Test 4: registri accessibili, correttamente codificati e aggiornati.

    Con il trimmer a fine corsa alto: fase A a riposo, fase B con la sequenza di test,
    fase C di nuovo a riposo. La C mostra che si aggiornano anche media, deviazione
    standard, max e min, non solo LastSample. Restituisce True se il test è superato.
    """
    expected = expected_for_test_seq()
    client = None
    test_mode_on = False
    passed = False
    try:
        client = connect_modbus(ip)
        print("\nFase A: trimmer a fine corsa alto, TestMode = 0")
        ok_a = check_at_rest(client)

        write_test_mode(client, 1)
        test_mode_on = True
        print(f"\nFase B: TestMode = 1, attendo {SETTLE_TIME} s che la finestra si riempia")
        print("Atteso: " + " | ".join(f"{k} {float(v):.2f}" for k, v in expected.items()))
        time.sleep(SETTLE_TIME)
        ok_b = check_sequence(client, expected)

        write_test_mode(client, 0)
        test_mode_on = False
        print(f"\nFase C: TestMode = 0, attendo {SETTLE_TIME} s che la finestra si riempia")
        time.sleep(SETTLE_TIME)
        ok_c = check_at_rest(client)

        passed = ok_a and ok_b and ok_c

    except KeyboardInterrupt:
        print("\nInterrotto (Ctrl+C)")

    except Exception as e:
        print(f"[ERR] {e}")

    finally:
        # Come nel T3: TestMode non deve restare a 1 dopo un errore o un Ctrl+C.
        if client:
            if test_mode_on:
                restore_test_mode(client)
            client.close()

    print("\nESITO T4:", "SUPERATO" if passed else "NON SUPERATO")
    return passed


def grafico(csv_path, png_path=None):
    """Disegna in un PNG l'andamento registrato da monitor (T2, T5); True se riuscito.

    Due pannelli con lo stesso asse dei tempi: in alto ultimo campione, media e fascia
    min-max della finestra; in basso la deviazione standard. Sono separati perché, con
    il segnale fermo, la deviazione standard vale pochi mV: sull'asse da 0 a 3,3 V
    sarebbe una riga piatta, e con un secondo asse y l'allineamento tra le due scale
    sarebbe arbitrario.
    """
    # matplotlib serve solo qui: così monitor e t3 non lo caricano e funzionano anche
    # dove non è installato. Figure, usata senza pyplot, non apre finestre.
    import matplotlib
    from matplotlib.figure import Figure

    try:
        with open(csv_path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except FileNotFoundError:
        print(f"[ERR] File non trovato: {csv_path}")
        return False
    if not rows:
        print(f"[ERR] {csv_path} non contiene letture")
        return False

    t = [float(r["t_s"]) for r in rows]
    volts = {name: [convert_to_voltage(int(r[name])) for r in rows]
             for name in ("last", "mean", "std", "max", "min")}
    png_path = png_path or str(Path(csv_path).with_suffix(".png"))

    with matplotlib.rc_context(PLOT_STYLE):
        fig = Figure(figsize=(8, 5), layout="constrained")
        top, bottom = fig.subplots(2, 1, sharex=True, height_ratios=[3, 1])
        fig.suptitle(Path(csv_path).name, x=0.01, ha="left")

        # La fascia è la finestra vista dal PLC: dopo un gradino verso l'alto il massimo
        # sale subito, il minimo solo quando i campioni vecchi escono dalla finestra.
        top.fill_between(t, volts["min"], volts["max"], color=COLOR_BAND, alpha=0.15,
                         linewidth=0, label="min-max della finestra")
        top.plot(t, volts["last"], color=COLOR_LAST, linewidth=0.75, label="ultimo campione")
        top.plot(t, volts["mean"], color=COLOR_MEAN, linewidth=1.5, label="media mobile")
        # Tutto il campo dell'ADC: i grafici delle varie prove restano confrontabili.
        # Il margine tiene visibili le linee a fine corsa, che altrimenti cadrebbero
        # sul bordo.
        top.set_ylim(-0.1, FULL_SCALE_V + 0.1)
        top.set_ylabel("tensione [V]")
        # Legenda in riga sopra il pannello: non copre mai i dati.
        top.legend(loc="lower left", bbox_to_anchor=(0, 1), ncols=3, borderaxespad=0)

        bottom.plot(t, volts["std"], color=COLOR_STD, linewidth=1.5)
        bottom.set_ylim(bottom=0)
        bottom.set_ylabel("dev. std [V]")
        bottom.set_xlabel("tempo [s]")

        fig.savefig(png_path, dpi=150)

    print(f"Grafico salvato in {png_path}")
    return True


def scada(ip):
    """Interfaccia SCADA minima: i registri del PLC in un grafico che si aggiorna da solo.

    È lo stesso schema di uno SCADA: polling ciclico dei registri (acquisizione) e
    pagina che li mostra (HMI), con lo stato della comunicazione sempre in vista.
    Legge come monitor, una richiesta per tutti i registri ogni SCADA_INTERVAL, e
    disegna come grafico, con gli stessi pannelli e colori, sugli ultimi
    SCADA_WINDOW secondi. Solo visualizzazione: non scrive TestMode, quindi chiudere
    la finestra non lascia mai il PLC in uno stato diverso da come lo si è trovato.
    """
    # pyplot, a differenza di Figure, apre la finestra e ne gestisce gli eventi.
    import matplotlib
    import matplotlib.pyplot as plt

    client = None
    try:
        # Nessuna ripetizione: con le 3 predefinite una lettura senza risposta terrebbe
        # ferma la finestra 4 × 3 s = 12 s prima di segnalare la perdita. Qui il nuovo
        # tentativo è già la lettura successiva, 0,25 s dopo.
        client = connect_modbus(ip, retries=0)
        with matplotlib.rc_context(PLOT_STYLE):
            fig = plt.figure(num=f"Smart Sensor - SCADA ({ip})", figsize=(9, 6),
                             layout="constrained")
            top, bottom = fig.subplots(2, 1, sharex=True, height_ratios=[3, 1])

            # Il riempimento si ridisegna a ogni lettura; questo iniziale, vuoto, serve
            # solo a dare la voce alla legenda.
            band = top.fill_between([], [], [], color=COLOR_BAND, alpha=0.15,
                                    linewidth=0, label="min-max della finestra")
            (line_last,) = top.plot([], [], color=COLOR_LAST, linewidth=0.75,
                                    label="ultimo campione")
            (line_mean,) = top.plot([], [], color=COLOR_MEAN, linewidth=1.5,
                                    label="media mobile")
            top.set_xlim(0, SCADA_WINDOW)
            # Un po' di margine: a fine corsa il segnale vale proprio 0 o 3,3 V e le
            # linee, sovrapposte al bordo, sparirebbero.
            top.set_ylim(-0.1, FULL_SCALE_V + 0.1)
            top.set_ylabel("tensione [V]")
            top.legend(loc="lower left", bbox_to_anchor=(0, 1), ncols=3, borderaxespad=0)

            (line_std,) = bottom.plot([], [], color=COLOR_STD, linewidth=1.5)
            bottom.set_ylabel("dev. std [V]")
            bottom.set_xlabel("tempo [s]")
            # Tre decimali fissi: le etichette non cambiano larghezza quando cambia la
            # scala, e il layout congelato più sotto resta giusto.
            bottom.yaxis.set_major_formatter("{x:.3f}")

            # Titolo e riga in fondo nascono qui con un testo provvisorio, così il primo
            # layout lascia loro lo spazio; nel ciclo cambia solo il testo.
            status_text = fig.suptitle("● connessione in corso", x=0.01, ha="left")
            # Monospaziato: le cifre hanno tutte la stessa larghezza e la riga non balla.
            values_text = fig.supxlabel("in attesa della prima lettura", x=0.01, ha="left",
                                        family="monospace")
            plt.pause(0.001)
            # Il layout costa quanto il resto del disegno: lo si calcola una volta e poi
            # si congela, tanto le dimensioni degli elementi non cambiano più.
            fig.set_layout_engine("none")

            history = deque()  # (t, last, mean, std, max, min) in volt
            t0 = next_read = time.monotonic()
            retry_at = t0
            while plt.fignum_exists(fig.number):
                now = time.monotonic()
                t = now - t0
                values = None
                if client.connected:
                    values = safe_read(client)
                    if values is None:
                        client.close()
                        retry_at = now + RECONNECT_INTERVAL
                        # Un punto vuoto interrompe le linee: alla riconnessione non le
                        # unisce un segmento che farebbe passare per misurati valori
                        # che nessuno ha letto.
                        history.append((t, *[float("nan")] * 5))
                        # Valori vecchi lasciati in vista sembrerebbero attuali.
                        values_text.set_text("nessun valore: connessione persa")
                elif now >= retry_at:
                    # Un tentativo per volta, non il ciclo di connect_modbus, che
                    # bloccherebbe la finestra finché il PLC non torna.
                    client.connect()
                    retry_at = time.monotonic() + RECONNECT_INTERVAL

                if values is not None:
                    last, mean, std, max_value, min_value, test_mode = values
                    history.append((t, *map(convert_to_voltage, values[:5])))
                    values_text.set_text(
                        f"Campione {convert_to_voltage(last):.3f} V   "
                        f"Media {convert_to_voltage(mean):.3f} V   "
                        f"Dev.std {convert_to_voltage(std):.3f} V   "
                        f"Max {convert_to_voltage(max_value):.3f} V   "
                        f"Min {convert_to_voltage(min_value):.3f} V   "
                        f"TestMode {test_mode}"
                    )
                while history and history[0][0] < t - SCADA_WINDOW:
                    history.popleft()

                # Lo stato si scrive anche a parole, non solo con il colore.
                if client.connected:
                    status_text.set_text(f"● connesso a {ip}:{PORT}")
                    status_text.set_color(COLOR_OK)
                else:
                    status_text.set_text(f"● connessione persa con {ip}:{PORT}: riprovo")
                    status_text.set_color(COLOR_LOST)

                if history:
                    ts, lasts, means, stds, maxs, mins = zip(*history)
                    band.remove()
                    band = top.fill_between(ts, mins, maxs, color=COLOR_BAND, alpha=0.15,
                                            linewidth=0)
                    line_last.set_data(ts, lasts)
                    line_mean.set_data(ts, means)
                    line_std.set_data(ts, stds)
                    # Scala che segue il dato, ma mai sotto 10 mV: con il segnale
                    # fermo il rumore riempirebbe tutto il pannello.
                    std_max = max((s for s in stds if not math.isnan(s)), default=0)
                    bottom.set_ylim(0, max(std_max * 1.2, 0.01))
                # La finestra scorre anche senza dati: un buco mostra che le letture
                # si sono fermate.
                top.set_xlim(max(0, t - SCADA_WINDOW), max(SCADA_WINDOW, t))

                # Cadenza fissa come in monitor; pause ridisegna e gestisce la finestra
                # mentre aspetta.
                next_read = max(next_read + SCADA_INTERVAL, time.monotonic())
                plt.pause(max(next_read - time.monotonic(), 0.001))

    except KeyboardInterrupt:
        print("\nInterrotto (Ctrl+C)")

    finally:
        if client:
            client.close()


def main():
    # Un sottocomando per ogni uso del client, ciascuno con i suoi argomenti.
    parser = argparse.ArgumentParser(description="Client Modbus TCP dello Smart Sensor")
    commands = parser.add_subparsers(dest="command", required=True)

    monitor_parser = commands.add_parser(
        "monitor", help="legge e mostra i registri; con --csv li registra"
    )
    monitor_parser.add_argument("ip", help="indirizzo IP del PLC")
    monitor_parser.add_argument("--csv", help="file CSV in cui registrare le letture")

    t3_parser = commands.add_parser(
        "t3", help="Test 3: confronta i valori del PLC con quelli attesi per la sequenza nota"
    )
    t3_parser.add_argument("ip", help="indirizzo IP del PLC")

    t4_parser = commands.add_parser(
        "t4", help="Test 4: registri accessibili, codificati e aggiornati; misura il periodo"
    )
    t4_parser.add_argument("ip", help="indirizzo IP del PLC")

    grafico_parser = commands.add_parser(
        "grafico", help="disegna in un PNG l'andamento di un CSV registrato da monitor"
    )
    grafico_parser.add_argument("csv", help="file CSV registrato con monitor --csv")
    grafico_parser.add_argument(
        "--png", help="file PNG da creare (predefinito: stesso nome del CSV)"
    )

    scada_parser = commands.add_parser(
        "scada", help="interfaccia SCADA: grafico dei registri aggiornato in tempo reale"
    )
    scada_parser.add_argument("ip", help="indirizzo IP del PLC")

    args = parser.parse_args()
    if args.command == "monitor":
        monitor(args.ip, args.csv)
    elif args.command == "t3":
        # Codice di uscita 0 se superato, 1 se no: il test si può usare in uno script.
        sys.exit(0 if t3(args.ip) else 1)
    elif args.command == "t4":
        sys.exit(0 if t4(args.ip) else 1)
    elif args.command == "grafico":
        sys.exit(0 if grafico(args.csv, args.png) else 1)
    elif args.command == "scada":
        scada(args.ip)


if __name__ == "__main__":
    main()
