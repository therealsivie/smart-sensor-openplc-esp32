"""Client Modbus TCP dello smart sensor (Progetto 14).

    python client/client.py monitor IP        legge e salva su CSV, Ctrl+C per finire
    python client/client.py t3 IP             Test 3 con la sequenza nota
    python client/client.py grafico FILE.csv  grafico di una registrazione
"""

import argparse
import csv
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException

# Stesso ordine degli holding register 0..5 (%MW0..%MW5 nel programma ST)
REGISTRI = ["LastSample", "MeanValue", "StdDev", "MaxValue", "MinValue", "TestMode"]
HR_TESTMODE = 5

# Fondo scala nominale: 12 bit x 16 = 65520 corrisponde a 3,3 V.
# La conversione sta qui e non nel PLC, che pubblica solo interi
VOLT_PER_UNITA = 3.3 / 65520

# Copia di TestSeq in main.st. I valori attesi si calcolano da qui con la
# libreria standard, cioè in modo indipendente dall'algoritmo del PLC
TEST_SEQ = [
    11000, 4000, 17000, 8000, 1000, 14000, 20000, 6000, 12000, 3000,
    18000, 9000, 15000, 2000, 7000, 19000, 5000, 13000, 10000, 16000,
]
# Il PLC arrotonda all'intero (errore massimo 0,5): oltre 1 unità è un errore vero
TOLLERANZA = 1
# La finestra è di 20 x 100 ms = 2 s: 3 s garantiscono che sia piena
ATTESA_FINESTRA = 3.0
DURATA_PERIODO = 20.0

# 5 letture al secondo: 10 punti nella finestra di 2 s bastano a vedere il gradino
INTERVALLO_MONITOR = 0.2


def leggi(client):
    """Legge i sei registri con una sola richiesta, così i valori sono dello stesso ciclo PLC."""
    risposta = client.read_holding_registers(0, count=len(REGISTRI))
    # Una risposta di errore del server non solleva eccezioni: va controllata
    if risposta.isError():
        raise ModbusException(f"lettura rifiutata: {risposta}")
    return dict(zip(REGISTRI, risposta.registers))


def scrivi_testmode(client, valore):
    risposta = client.write_register(HR_TESTMODE, valore)
    if risposta.isError():
        raise ModbusException(f"scrittura di TestMode rifiutata: {risposta}")


def monitor(client, percorso):
    # "x" rifiuta un file esistente: una prova registrata non va sovrascritta
    with open(percorso, "x", newline="", encoding="utf-8") as file:
        righe = csv.writer(file)
        righe.writerow(["t_s"] + REGISTRI)
        print(f"Registro su {percorso}. Ctrl+C per finire.")
        inizio = time.monotonic()
        try:
            while True:
                valori = leggi(client)
                # Si salva l'istante effettivo: la rete rende l'intervallo non costante
                t = time.monotonic() - inizio
                righe.writerow([f"{t:.2f}"] + list(valori.values()))
                # Nel CSV vanno i valori originali; i volt, derivati, solo a schermo
                testo = "  ".join(
                    f"{nome} {valori[nome]:5d} ({valori[nome] * VOLT_PER_UNITA:.3f} V)"
                    for nome in REGISTRI[:HR_TESTMODE]
                )
                print(f"{t:7.2f} s  {testo}  TestMode {valori['TestMode']}")
                time.sleep(INTERVALLO_MONITOR)
        except KeyboardInterrupt:
            print("Registrazione terminata.")


def confronta(valori):
    """Confronta le statistiche lette con quelle teoriche della sequenza nota."""
    attesi = {
        "MeanValue": statistics.mean(TEST_SEQ),
        "StdDev": statistics.stdev(TEST_SEQ),  # campionaria, divisore n-1 come nel PLC
        "MaxValue": max(TEST_SEQ),
        "MinValue": min(TEST_SEQ),
    }
    # LastSample cambia a ogni ciclo: si può solo verificare che sia della sequenza
    superato = valori["LastSample"] in TEST_SEQ
    print(f"LastSample letto {valori['LastSample']}: "
          f"{'della sequenza' if superato else 'NON della sequenza'}")
    for nome, atteso in attesi.items():
        scarto = abs(valori[nome] - atteso)
        ok = scarto <= TOLLERANZA
        superato = superato and ok
        print(f"{nome:10s} letto {valori[nome]:5d}  teorico {atteso:8.2f}  "
              f"scarto {scarto:.2f}  {'OK' if ok else 'ERRORE'}")
    return superato


def misura_periodo(client):
    """Misura il periodo reale di campionamento usando la sequenza come contatore."""
    print(f"Misuro il periodo di campionamento per {DURATA_PERIODO:.0f} s...")
    precedente = leggi(client)["LastSample"]
    inizio = time.monotonic()
    campioni = 0
    trascorso = 0.0
    while trascorso < DURATA_PERIODO:
        attuale = leggi(client)["LastSample"]
        trascorso = time.monotonic() - inizio
        # I valori della sequenza sono tutti diversi: la posizione dice quanti campioni
        # sono passati, anche se un ritardo di rete ne fa saltare qualcuno (massimo 19)
        campioni += (TEST_SEQ.index(attuale) - TEST_SEQ.index(precedente)) % len(TEST_SEQ)
        precedente = attuale
        time.sleep(0.02)
    if campioni == 0:
        print("LastSample non cambia: il programma PLC è fermo.")
        return False
    print(f"{campioni} campioni in {trascorso:.2f} s: periodo {trascorso / campioni * 1000:.1f} ms")
    return True


def t3(client):
    try:
        scrivi_testmode(client, 1)
        print(f"TestMode = 1, attendo {ATTESA_FINESTRA:.0f} s che la finestra si riempia...")
        time.sleep(ATTESA_FINESTRA)
        # Il periodo si misura solo a confronto riuscito: prima non si sa se
        # LastSample appartiene davvero alla sequenza
        superato = confronta(leggi(client)) and misura_periodo(client)
    finally:
        # Anche dopo un errore o Ctrl+C: altrimenti il sensore resterebbe sui dati di prova.
        # Connessione nuova, perché quella interrotta può avere una risposta in sospeso
        client.close()
        try:
            scrivi_testmode(client, 0)
            print("TestMode riportato a 0.")
        except ModbusException:
            print("ATTENZIONE: TestMode non riportato a 0. Riavviare l'ESP32.")
            raise
    print("TEST 3 SUPERATO" if superato else "TEST 3 NON SUPERATO")
    return superato


def grafico(percorso):
    # Importato qui: monitor e t3 funzionano anche senza matplotlib
    from matplotlib.figure import Figure

    with open(percorso, newline="", encoding="utf-8") as file:
        righe = list(csv.DictReader(file))
    if not righe:
        raise ValueError(f"{percorso} non contiene letture")
    t = [float(riga["t_s"]) for riga in righe]
    colonne = {nome: [int(riga[nome]) for riga in righe] for nome in REGISTRI}

    figura = Figure(figsize=(9, 6), layout="constrained")
    # Due riquadri e non due scale sullo stesso: a segnale fermo la deviazione standard è
    # molto più piccola e un secondo asse y suggerirebbe confronti inesistenti
    sopra, sotto = figura.subplots(2, 1, sharex=True, height_ratios=[2, 1])
    sopra.fill_between(t, colonne["MinValue"], colonne["MaxValue"], color="#e4e4e4",
                       label="MinValue-MaxValue")
    # Segno diverso oltre al colore: si distinguono anche in stampa in bianco e nero
    sopra.plot(t, colonne["LastSample"], color="#257de0", linewidth=1, marker="o",
               markersize=3, label="LastSample")
    sopra.plot(t, colonne["MeanValue"], color="#f47230", linewidth=2.5, label="MeanValue")
    sopra.set_ylabel("Valore (unità ADC)")
    sopra.set_title(f"Smart sensor: {Path(percorso).stem}")
    sopra.legend(loc="lower center", bbox_to_anchor=(0.5, 1.08), ncols=3, frameon=False)
    sotto.plot(t, colonne["StdDev"], color="#257de0", linewidth=2)
    sotto.set_ylabel("StdDev (unità ADC)")
    sotto.set_xlabel("Tempo (s)")
    for riquadro in (sopra, sotto):
        riquadro.set_ylim(bottom=0)
        riquadro.grid(color="#e8e8e8", linewidth=0.8)
        riquadro.set_axisbelow(True)
        riquadro.spines[["top", "right"]].set_visible(False)
    uscita = Path(percorso).with_suffix(".png")
    figura.savefig(uscita, dpi=150)
    print(f"Grafico salvato in {uscita}")


def main():
    parser = argparse.ArgumentParser(description="Client Modbus TCP dello smart sensor")
    comandi = parser.add_subparsers(dest="comando", required=True)
    p = comandi.add_parser("monitor", help="legge periodicamente e salva su CSV")
    p.add_argument("ip")
    # Nome con data e ora: ogni prova ha il suo file
    p.add_argument("--csv", default=f"prova_{datetime.now():%Y%m%d_%H%M%S}.csv")
    p = comandi.add_parser("t3", help="Test 3 con la sequenza nota")
    p.add_argument("ip")
    p = comandi.add_parser("grafico", help="disegna una registrazione")
    p.add_argument("csv")
    argomenti = parser.parse_args()

    try:
        if argomenti.comando == "grafico":
            grafico(argomenti.csv)
            return 0
        # Porta 502 e unit id 1 sono i valori predefiniti di pymodbus e del server OpenPLC
        with ModbusTcpClient(argomenti.ip) as client:
            # Se la connessione fallisce pymodbus non solleva eccezioni: meglio fermarsi
            # subito, prima di scrivere TestMode
            if not client.connected:
                raise ModbusException(f"nessuna risposta da {argomenti.ip}")
            if argomenti.comando == "monitor":
                monitor(client, argomenti.csv)
                return 0
            return 0 if t3(client) else 1
    except (ModbusException, OSError, ValueError) as errore:
        print(f"Errore: {errore}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrotto.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
