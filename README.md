# Smart Sensor tramite Soft PLC

Progetto 14 del corso PLC e SCADA (Prof. Stefano Rinaldi). Un ESP32 WROOM con il
runtime di OpenPLC campiona un segnale analogico ogni 100 ms. Su una finestra mobile
di 20 campioni (2 s) calcola media, deviazione standard, massimo e minimo, e li
espone in rete con Modbus TCP. Un client Python li legge, li converte in volt, li
registra in CSV e ne disegna il grafico.

## Hardware

| Componente | Collegamento |
|---|---|
| Trimmer da 10 kΩ | Estremi a **3V3** e **GND**, cursore a **GPIO34** |
| LED con resistenza da 220 Ω-1 kΩ (facoltativo) | GPIO25 → resistenza → anodo del LED, catodo a GND |
| Cavo USB | Alimentazione e caricamento del programma (COM3 nelle prove) |

- Il trimmer va alimentato da 3V3, **mai da 5 V**: l'ingresso dell'ESP32 accetta al
  massimo 3,3 V.
- GPIO34 appartiene all'ADC1, l'unico convertitore utilizzabile con il Wi-Fi attivo.
- GPIO25 è il DAC1: il LED segue la media mobile e si accende solo sopra circa 1,8 V.

## Struttura

```
plc/openplc-project/
  Acquisizione/        primo programma (Fase 2): legge l'ingresso, senza rete
  SmartSensor/         programma completo (Fasi 3 e 4)
    pous/programs/main.st                codice ST
    devices/pin-mapping.json             GPIO34 → %IW0, GPIO25 → %QW0
    devices/servers/modbus.json          server Modbus TCP
    devices/configuration.example.json   modello della configurazione del dispositivo
client/                client.py, requirements.txt
docs/collaudo/         prove T1-T5: procedure, esiti, CSV e grafici
docs/riferimenti/      traccia del progetto
```

## Software

- OpenPLC Editor 4.4.0 con il supporto per le schede ESP32.
- Python 3 (provato con 3.13).
- Facoltativo: `openplc-cli`, per compilare e caricare da riga di comando.

## Configurazione

La configurazione del dispositivo contiene nome e password della rete Wi-Fi in
chiaro, quindi `devices/configuration.json` non è versionato (vedi `.gitignore`).
Dalla radice del repository si crea a partire dal modello, per entrambi i progetti:

```
copy plc\openplc-project\Acquisizione\devices\configuration.example.json plc\openplc-project\Acquisizione\devices\configuration.json
copy plc\openplc-project\SmartSensor\devices\configuration.example.json plc\openplc-project\SmartSensor\devices\configuration.json
```

In `SmartSensor` si sostituiscono poi `NOME_RETE` e `PASSWORD_RETE`, che compaiono
due volte, con i dati della rete; in alternativa si inseriscono nelle impostazioni
del dispositivo dell'Editor. La rete deve essere a 2,4 GHz, l'unica banda supportata
dall'ESP32. `Acquisizione` non usa la rete e non richiede altre modifiche.

Il resto è già nel repository: scheda ESP32 WROOM, mappatura dei pin, task da
`T#100ms` e server Modbus (porta 502, slave 1).

## Compilazione e caricamento

Con l'Editor:

1. Aprire la cartella del progetto, ad esempio `plc/openplc-project/Acquisizione`.
2. Scegliere la scheda ESP32 WROOM e la porta seriale (COM3).
3. Premere *Upload*, che compila e carica il programma. Se il debugger è collegato
   va prima scollegato, perché tiene occupata la porta seriale.

L'ordine è quello della traccia:

1. **`Acquisizione`**. Nel debugger dell'Editor `Sample` segue il trimmer e `Cycles`
   cresce di circa 10 al secondo, cioè un ciclo ogni 100 ms.
2. **`SmartSensor`**. Il programma completo, letto in rete dal client.

In alternativa, da riga di comando. Il percorso del progetto deve essere assoluto:

```
openplc-cli compile "C:\percorso\del\repository\plc\openplc-project\SmartSensor"
openplc-cli upload "C:\percorso\del\repository\plc\openplc-project\SmartSensor" --port COM3 --target "ESP32 WROOM" -y
```

Su Windows il debug via seriale di `openplc-cli` non funziona: per osservare le
variabili si usa il debugger dell'Editor.

## Avvio

Dopo il caricamento l'ESP32 si collega al Wi-Fi e ottiene l'indirizzo IP via DHCP.
Il firmware non lo stampa, quindi va cercato:

- nell'elenco dei client del router;
- oppure con `arp -a`, alla riga con l'indirizzo fisico della scheda.

Si verifica che il server risponda con `Test-NetConnection <ip> -Port 502`. Nelle
prove l'indirizzo era 192.168.3.121.

Il client si prepara una volta sola, dalla radice del repository:

```
python -m venv .venv
.venv\Scripts\pip install -r client\requirements.txt
.venv\Scripts\python client\client.py monitor <ip>
```

## Mappa Modbus TCP

Server sulla porta 502, slave 1. Tutti i valori sono holding register: si leggono
con la funzione 03 e `TestMode` si scrive con la funzione 06. Gli indirizzi sono
quelli del protocollo, a partire da 0.

| Indirizzo | Variabile PLC | Nome | Accesso | Contenuto |
|---|---|---|---|---|
| 0 | `%QW0` | `Led_OUT` | R | Copia di `MeanValue` sull'uscita GPIO25; il client non lo legge |
| 1 | `%MW0` | `LastSample` | R | Ultimo campione acquisito |
| 2 | `%MW1` | `MeanValue` | R | Media mobile sugli ultimi 20 campioni |
| 3 | `%MW2` | `StdDev` | R | Deviazione standard campionaria (divisore n−1) |
| 4 | `%MW3` | `MaxValue` | R | Massimo della finestra |
| 5 | `%MW4` | `MinValue` | R | Minimo della finestra |
| 6 | `%MW5` | `TestMode` | R/W | 0 = ingresso analogico, 1 = sequenza nota (T3) |

- **Formato.** `UINT` a 16 bit, un registro per valore, in scala grezza 0..65520: il
  firmware porta l'ADC da 12 a 16 bit moltiplicando per 16 (4095 × 16 = 65520).
- **Conversione.** Volt = grezzo × 3,3 / 65520. Vale anche per `StdDev`, che è
  una differenza e quindi non ha offset. Media e deviazione standard sono arrotondate
  all'intero.
- **Posizione dei `%MW`.** Nel blocco degli holding register i `%MW` seguono i `%QW`:
  con un'uscita `%QW0` partono dall'indirizzo 1.
- **Accesso R.** Il programma riscrive questi registri a ogni ciclo: una scrittura
  dall'esterno verrebbe sovrascritta entro 100 ms.
- **Avvio.** Nei primi 2 s le statistiche si calcolano sui campioni già acquisiti.

## Verifica del funzionamento

I comandi si lanciano dalla radice con `.venv\Scripts\python client\client.py`:

| Comando | Cosa fa | Esito atteso |
|---|---|---|
| `monitor <ip> [--csv file.csv]` | Legge i registri ogni 0,1 s e li stampa grezzi e in volt; con `--csv` li registra | Girando il trimmer `LastSample` cambia subito, `MeanValue` raggiunge il nuovo livello in circa 2 s; a trimmer fermo `StdDev` vale pochi mV |
| `t3 <ip>` | Porta `TestMode` a 1, attende che la finestra contenga la sequenza nota, confronta i valori e rimette `TestMode` a 0 anche in caso di errore | Media 10500, deviazione standard 5916, max 20000, min 1000, con scarto massimo di 1; codice di uscita 0 |
| `t4 <ip>` | Con il trimmer a fine corsa alto, verifica i registri a riposo, con la sequenza di test e di nuovo a riposo; misura il periodo di campionamento | Valori attesi in ogni fase, periodo di 100 ms ± 1%; codice di uscita 0 |
| `grafico file.csv [--png file.png]` | Disegna un CSV di `monitor`: volt con la fascia min-max e deviazione standard | Un PNG con lo stesso nome del CSV, se `--png` manca |
| `scada <ip>` | Interfaccia SCADA: finestra con gli ultimi 30 s di campione, media, fascia min-max e deviazione standard, aggiornata ogni 0,25 s, e lo stato della connessione. Solo lettura | Il grafico segue il trimmer; staccando il PLC lo stato diventa rosso e, al ritorno, si riconnette da solo |

Procedure, esiti ed evidenze delle prove T1-T5 sono in
[`docs/collaudo/collaudo.md`](docs/collaudo/collaudo.md).
