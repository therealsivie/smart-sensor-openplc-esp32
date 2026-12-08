"""Client Modbus TCP dello Smart Sensor (Fase 4 della traccia).

Legge dal PLC i registri esportati e li mostra sia grezzi sia in volt; a richiesta
li registra in un CSV, che serve come evidenza delle prove nel tempo (T2, T5), e ne
disegna il grafico. Usa solo Modbus TCP e non l'ambiente di programmazione del PLC:
è ciò che il T4 chiede di verificare.

Uso:
    python client/client.py monitor <ip> [--csv file.csv]
    python client/client.py t3 <ip>
    python client/client.py grafico <file.csv> [--png file.png]
"""

import argparse
import csv
import socket
import statistics
import sys
import time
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

# Test 3. TEST_SEQ è una copia di TestSeq in main.st: se cambia lì, va cambiata qui.
TEST_SEQ = [11000, 4000, 17000, 8000, 1000, 14000, 20000, 6000, 12000, 3000,
            18000, 9000, 15000, 2000, 7000, 19000, 5000, 13000, 10000, 16000]
TEST_MODE_REGISTER = 6  # HR6 = %MW5
T3_SETTLE = 3  # s: la finestra di 20 campioni da 100 ms si riempie in 2 s, più un margine
T3_READS = 5
T3_READ_INTERVAL = 0.5  # 5 letture in 2 s: coprono un giro intero del buffer
# I registri sono interi arrotondati (la deviazione standard 5916,08 arriva come 5916):
# una unità assorbe l'arrotondamento, niente di più.
T3_TOLERANCE = 1

# Grafico. Ogni grandezza ha sempre lo stesso colore, in entrambi i pannelli e in tutti
# i grafici. I quattro colori restano distinguibili anche con protanopia e deuteranopia
# (verificato con una simulazione); dove il contrasto sul bianco è basso, la legenda
# dice comunque cosa è ogni linea.
COLOR_LAST = "#257de0"  # blu
COLOR_MEAN = "#f47230"  # arancione
COLOR_BAND = "#00b894"  # acqua
COLOR_STD = "#f2a600"   # giallo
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


def connect_modbus(ip):
    """Si connette al PLC, riprovando finché non risponde."""
    while True:
        try:
            client = ModbusTcpClient(ip, port=PORT)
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


def t3(ip):
    """Test 3: confronta i valori del PLC con quelli attesi per TEST_SEQ.

    Gli attesi li calcola statistics, in doppia precisione e con lo stesso divisore
    n-1 del PLC: un riferimento indipendente dal calcolo in REAL a 32 bit del PLC.
    Le letture coprono un giro intero del buffer: la finestra contiene sempre tutta
    la sequenza, in ordine diverso, quindi i valori non devono cambiare.
    Restituisce True se il test è superato.
    """
    expected = {
        "media": statistics.mean(TEST_SEQ),
        "dev.std": statistics.stdev(TEST_SEQ),
        "max": max(TEST_SEQ),
        "min": min(TEST_SEQ),
    }
    print("Atteso: " + " | ".join(f"{k} {float(v):.2f}" for k, v in expected.items()))

    client = None
    passed = False
    try:
        client = connect_modbus(ip)
        write_test_mode(client, 1)
        print(f"TestMode = 1, attendo {T3_SETTLE} s che la finestra si riempia")
        time.sleep(T3_SETTLE)

        print(f"{'n':>2} | " + " | ".join(f"{k:^13}" for k in expected) + " | last  | test | esito")
        all_ok = True
        for n in range(1, T3_READS + 1):
            values = safe_read(client)
            if values is None:
                raise ConnectionError("lettura fallita")

            last, mean, std, max_value, min_value, test_mode = values
            read = {"media": mean, "dev.std": std, "max": max_value, "min": min_value}
            errors = {k: read[k] - expected[k] for k in expected}
            ok = (all(abs(e) <= T3_TOLERANCE for e in errors.values())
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
            try:
                write_test_mode(client, 0)
                print("TestMode = 0: il sensore è tornato sull'ADC")
            except Exception as e:
                print(f"[ERR] TestMode non rimesso a 0 ({e}): "
                      "scrivere 0 in HR6 prima di usare il sensore")
            client.close()

    print("ESITO T3:", "SUPERATO" if passed else "NON SUPERATO")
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
        top.set_ylim(0, FULL_SCALE_V)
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

    grafico_parser = commands.add_parser(
        "grafico", help="disegna in un PNG l'andamento di un CSV registrato da monitor"
    )
    grafico_parser.add_argument("csv", help="file CSV registrato con monitor --csv")
    grafico_parser.add_argument(
        "--png", help="file PNG da creare (predefinito: stesso nome del CSV)"
    )

    args = parser.parse_args()
    if args.command == "monitor":
        monitor(args.ip, args.csv)
    elif args.command == "t3":
        # Codice di uscita 0 se superato, 1 se no: il test si può usare in uno script.
        sys.exit(0 if t3(args.ip) else 1)
    elif args.command == "grafico":
        sys.exit(0 if grafico(args.csv, args.png) else 1)


if __name__ == "__main__":
    main()
