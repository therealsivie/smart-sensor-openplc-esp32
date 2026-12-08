"""Client Modbus TCP dello Smart Sensor (Fase 4 della traccia).

Legge dal PLC i registri esportati e li mostra sia grezzi sia in volt; a richiesta
li registra in un CSV, che serve come evidenza delle prove nel tempo (T2, T5).
Usa solo Modbus TCP e non l'ambiente di programmazione del PLC: è ciò che il T4
chiede di verificare.

Uso:
    python client/client.py monitor <ip> [--csv file.csv]
"""

import argparse
import csv
import socket
import time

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


def main():
    # Un sottocomando per ogni uso del client, ciascuno con i suoi argomenti.
    parser = argparse.ArgumentParser(description="Client Modbus TCP dello Smart Sensor")
    commands = parser.add_subparsers(dest="command", required=True)

    monitor_parser = commands.add_parser(
        "monitor", help="legge e mostra i registri; con --csv li registra"
    )
    monitor_parser.add_argument("ip", help="indirizzo IP del PLC")
    monitor_parser.add_argument("--csv", help="file CSV in cui registrare le letture")

    args = parser.parse_args()
    if args.command == "monitor":
        monitor(args.ip, args.csv)


if __name__ == "__main__":
    main()
