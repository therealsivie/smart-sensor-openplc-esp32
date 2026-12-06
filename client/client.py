from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusIOException
import time
import socket

IP = ""
PORT = 502
POLL_INTERVAL = 0.1
RECONNECT_INTERVAL = 3

def connect_modbus():
    """Try to establish a Modbus TCP connection with retries."""
    while True:
        try:
            client = ModbusTcpClient(IP, port=PORT)
            if client.connect():
                print("[OK] Connected to SOFT-PLC")
                return client
            else:
                print("[ERR] Cannot connect. Retrying...")
        except Exception as e:
            print(f"[EXC] Error during connection: {e}")

        time.sleep(RECONNECT_INTERVAL)


def safe_read(client: ModbusTcpClient):
    """Safe wrapper around Modbus read with full error protection."""
    try:
        rr = client.read_holding_registers(address=1, count=3, device_id=1)
        if isinstance(rr, ModbusIOException):
            raise ConnectionError("Modbus IO exception (timeout or broken socket)")

        if rr.isError():
            raise ValueError(f"Modbus returned error: {rr}")

        if not hasattr(rr, "registers") or len(rr.registers) < 3:
            raise ValueError("Invalid register length")

        return rr.registers

    except (socket.error, ConnectionError) as e:
        print(f"[CONN ERR] {e}")
        return None

    except Exception as e:
        print(f"[GEN ERR] {e}")
        return None

def convert_to_voltage(raw_value):
    """Convert raw register value to voltage (0-3.3V)"""
    return (raw_value / 65535) * 3.3

def main():
    client = connect_modbus()

    while True:
        values = safe_read(client)

        if values is None:
            print("[WARN] Lost connection. Reconnecting...")
            client.close()
            client = connect_modbus()
            continue

        last, avg, devstd = values
        real_last = convert_to_voltage(last)

        print(f"Ultimo: {last}  |  Media: {avg}  |  Dev.Std: {devstd} |  Ultimo (V): {real_last:.2f} V")

        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
