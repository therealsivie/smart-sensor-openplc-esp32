# Progettazione dello Smart Sensor (Fase 1)

Documento di progetto del **Progetto 14 – Realizzazione di uno Smart Sensor tramite Soft PLC**. Definisce l'architettura, le variabili, la mappa Modbus e motiva ogni scelta. I paragrafi citati con § sono quelli della specifica (`riferimenti/Progetto 14 spec.pdf`).

I valori riportati qui sono **di progetto** (teorici o attesi). Quelli misurati saranno documentati in `collaudo/`.

## 1. Requisiti e come vengono soddisfatti

| N. | Requisito minimo (§5) | Soluzione |
|---|---|---|
| 1 | Soft PLC su Raspberry Pi o ESP32 | ESP32 WROOM programmato con OpenPLC Editor |
| 2 | Acquisizione ed elaborazione in Structured Text | Un solo `PROGRAM` in ST |
| 3 | Almeno un segnale analogico da ingresso fisico | Potenziometro sull'ADC, GPIO34 |
| 4 | Filtro a media mobile su 20 campioni | Buffer circolare di 20 elementi |
| 5 | Indici statistici sugli ultimi 20 campioni | Deviazione standard, massimo, minimo |
| 6 | Esportazione mediante Modbus TCP | Server Modbus TCP sull'ESP32, via Wi-Fi |
| 7 | Lettura con un client esterno | Script Python su PC |
| 8 | Prove di collaudo documentate | Test 1–5 (§4, Fase 5) |

Altri vincoli del §5: periodicità definita (sezione 4), campioni coerenti con la finestra (sezione 6), fase iniziale documentata (sezione 6).

## 2. Architettura hardware

```mermaid
flowchart LR
    P["Potenziometro<br/>tra 3V3 e GND"] -->|"0–3,3 V<br/>GPIO34 / ADC1"| E["ESP32 WROOM<br/>Soft PLC OpenPLC<br/>server Modbus TCP"]
    E <-->|Wi-Fi| R["Access point"]
    R <-->|Rete locale| C["PC<br/>client Python"]
```

| Terminale del potenziometro | ESP32 |
|---|---|
| Estremo 1 | 3V3 |
| Cursore | GPIO34 |
| Estremo 2 | GND |

**Attenzione:** l'alimentazione va presa da **3V3 e mai da 5 V**. Gli ingressi dell'ESP32 non tollerano 5 V.

**Circuito di adattamento (§2.1).** Il potenziometro collegato tra 3V3 e GND è un partitore: qualunque sia la posizione del cursore, la tensione resta tra 0 e 3,3 V, cioè nel campo dell'ingresso. Non servono quindi altri componenti.

**Compatibilità verificata (§2.2).** Il pacchetto Espressif dell'Editor gestisce gli ingressi analogici (`hal/arduino/esp32.cpp`): legge l'ADC a 12 bit e moltiplica per 16, quindi `%IW0` va da 0 a 4095 × 16 = **65520**, a passi di 16. Nel *pin mapping* del progetto è dichiarato il solo GPIO34, associato a `%IW0`: gli altri pin non servono e restano liberi.

## 3. Architettura software

| Strato | Componente | Compito |
|---|---|---|
| Sviluppo | OpenPLC Editor 4.4.0, pacchetto Espressif 2.3.0 | Scrivere, compilare e caricare il programma |
| Esecuzione | Runtime OpenPLC sull'ESP32 | Ciclo di scan, lettura dell'ADC, server Modbus |
| Applicazione | Programma ST | Acquisizione, buffer, calcoli, pubblicazione |
| Esterno | Client Python (`pymodbus`) | Lettura periodica, registrazione, verifica |

Il programma ST viene compilato nel firmware ed eseguito ciclicamente. A ogni ciclo:

```mermaid
flowchart TD
    W["Attesa dell'inizio del ciclo (100 ms)"] --> I["Lettura ingressi: ADC → %IW0"]
    I --> A["1. Acquisizione del campione"]
    A --> B["2. Buffer circolare"]
    B --> M["3. Media, massimo, minimo"]
    M --> S["4. Deviazione standard"]
    S --> P["5. Pubblicazione in %MW0..%MW4"]
    P --> T["Servizio Modbus"]
    T --> W
```

Il runtime serve Modbus dopo la logica e di nuovo nel tempo libero tra un ciclo e l'altro, mai durante il calcolo. Per questo **una sola richiesta che legge tutti i registri restituisce valori dello stesso ciclo**.

## 4. Acquisizione e periodo di campionamento

- **Modalità:** un campione a ogni ciclo del task.
- **Periodo:** **100 ms** (10 campioni al secondo), pari all'intervallo del task.
- **Finestra del filtro:** 20 × 100 ms = **2 s**.

Motivazione del periodo:

1. **Segnale.** Un potenziometro mosso a mano varia lentamente, al più pochi Hz. Con 10 Hz si osservano variazioni fino a 5 Hz (limite di Nyquist).
2. **Filtro.** Con una finestra di 2 s la risposta al gradino è ben visibile da un client che legge più volte al secondo. Con 10 ms durerebbe 0,2 s e sarebbe difficile da osservare.
3. **Piattaforma.** 100 ms lasciano ampio margine per il calcolo e per servire Modbus nello stesso ciclo.
4. **Periodicità.** Il runtime legge gli ingressi a ogni ciclo e calcola l'istante successivo sommando il periodo al precedente (`last_run += scan_cycle`): un ritardo non si accumula sui cicli seguenti. Non è però un sistema hard real-time, quindi il singolo ciclo può avere una piccola variazione. Il periodo medio reale sarà misurato nel collaudo.

## 5. Variabili

| Variabile | Tipo | Indirizzo | Ruolo |
|---|---|---|---|
| `AI_Raw` | UINT | `%IW0` | Valore dell'ADC, 0–65520 |
| `LastSample` | UINT | `%MW0` | Ultimo campione, prima del filtro |
| `MeanValue` | UINT | `%MW1` | Media mobile |
| `StdDev` | UINT | `%MW2` | Deviazione standard |
| `MaxValue` | UINT | `%MW3` | Massimo |
| `MinValue` | UINT | `%MW4` | Minimo |
| `TestMode` | UINT | `%MW5` | 0 = ADC, 1 = sequenza di prova |
| `Buffer` | ARRAY[0..19] OF UINT | – | Ultimi 20 campioni |
| `Index` | INT | – | Prossima posizione da scrivere |
| `Count` | INT | – | Campioni validi, al massimo 20 |
| `TestSeq` | ARRAY[0..19] OF UINT | – | Sequenza nota per il Test 3 |
| `Sample` | UINT | – | Campione del ciclo corrente |
| `MaxV`, `MinV` | UINT | – | Massimo e minimo in costruzione |
| `Sum`, `Mean`, `Diff`, `SumSq`, `Sigma` | REAL | – | Passaggi intermedi dei calcoli |
| `i` | INT | – | Indice dei cicli |

## 6. Elaborazione

**Buffer circolare.** Il nuovo campione sostituisce il più vecchio nella posizione `Index`, che poi avanza e torna a 0 dopo 19. L'ordine dei campioni nel buffer non conta: media, deviazione standard, massimo e minimo non dipendono dall'ordine.

**Fase iniziale.** Nei primi 2 s i campioni sono meno di 20. Si calcola sui soli `Count` campioni presenti, come ammesso dal §5. Con un solo campione la deviazione standard vale 0, perché il divisore n−1 sarebbe nullo.

**Formule**, con n = `Count`:

- media: $\bar{x} = \frac{1}{n}\sum x_i$
- deviazione standard campionaria: $s = \sqrt{\frac{1}{n-1}\sum (x_i-\bar{x})^2}$

**Sequenza per il Test 3.** Con `TestMode = 1` i campioni vengono da `TestSeq`: i valori 1000, 2000, …, 20000 in ordine mescolato. Così il primo elemento non è né il minimo né il massimo e la prova verifica davvero le due ricerche.

| Grandezza | Valore teorico | Valore atteso nel registro |
|---|---|---|
| Media | 10500 | 10500 |
| Deviazione standard (n−1) | 5916,08 | 5916 |
| Massimo | 20000 | 20000 |
| Minimo | 1000 | 1000 |

Con divisore n la deviazione standard sarebbe 5766: la prova distingue quindi anche un'eventuale formula sbagliata.

## 7. Mappa Modbus TCP

- **Server:** ESP32, porta **502**, unit id **1**.
- **Area:** holding register, indirizzi a partire da 0.
- **Lettura:** funzione 03. **Scrittura di `TestMode`:** funzione 06.

| Registro | PLC | Nome | Accesso | Contenuto |
|---|---|---|---|---|
| 0 | `%MW0` | `LastSample` | R | Ultimo campione |
| 1 | `%MW1` | `MeanValue` | R | Media mobile |
| 2 | `%MW2` | `StdDev` | R | Deviazione standard |
| 3 | `%MW3` | `MaxValue` | R | Massimo |
| 4 | `%MW4` | `MinValue` | R | Minimo |
| 5 | `%MW5` | `TestMode` | R/W | 0 = ADC, 1 = sequenza di prova |

**Formato dei dati.** Ogni valore è un intero senza segno a 16 bit in un solo registro, nella scala dell'ADC (0–65520). La conversione in volt spetta al client:

$$V = raw \cdot \frac{3{,}3}{65520}$$

Esempio: 32760 → 1,65 V. La conversione vale per tutti e cinque i valori, deviazione standard compresa.

**Sola lettura.** Modbus consente di scrivere qualunque holding register. I registri 0–4 sono di sola lettura per convenzione: un eventuale valore scritto dal client viene sovrascritto al ciclo successivo.

**Corrispondenza degli indirizzi.** Nel runtime i `%MW` seguono i `%QW` (`Baremetal/modbus_registers.cpp`). Nel *Buffer Mapping* del server Modbus si impostano `mwCount = 6` e `qwCount = 0`: nella compilazione per ESP32 risultano `MAX_ANALOG_OUTPUT 0` e `MAX_MEMORY_WORD 6`, quindi `%MW0` è il registro 0. **Nel simulatore dell'Editor** queste dimensioni non sono applicate (il default è di 32 `%QW`) e gli stessi valori si trovano a partire dal registro 32.

## 8. Scelte e motivazioni

| Scelta | Perché | Alternativa scartata |
|---|---|---|
| ESP32 WROOM | Ha ingressi analogici integrati | Raspberry Pi: non ne ha, il segnale andrebbe emulato (§2) |
| OpenPLC Editor 4.4.0, pacchetto Espressif 2.3.0 | Supporta ESP32, ADC e server Modbus TCP | – |
| GPIO34 | È su ADC1, utilizzabile con il Wi-Fi attivo | Pin di ADC2: in conflitto con il Wi-Fi |
| Solo il potenziometro come adattamento | Il partitore a 3,3 V resta già nel campo dell'ingresso; il rumore è trattato dalla media mobile | Condensatore o amplificatore operazionale: componenti non necessari |
| Periodo di 100 ms dato dal task | Vedi sezione 4 | Timer `TON`: più codice per lo stesso risultato |
| Buffer circolare | Consigliato dal §3: una sola scrittura per ciclo | Scorrimento dell'array: 19 spostamenti per ciclo |
| Ricalcolo completo a ogni ciclo | Semplice da leggere e senza errori accumulati; 20 elementi sono pochi | Aggiornamento incrementale della somma: più veloce ma meno chiaro |
| Calcolo sui campioni disponibili all'avvio | Valori utili da subito, ammesso dal §5 | Attendere 20 campioni: richiede di segnalare al client che i dati non sono validi |
| Deviazione standard con n−1 | I 20 campioni sono un campione del segnale, non l'intera popolazione; la specifica non fissa la formula | Divisore n |
| Due cicli `FOR` | La deviazione standard richiede la media già calcolata | Formula in un solo passaggio: differenza di numeri grandi, meno precisa in `REAL` |
| Somma in `REAL` | Al massimo 20 × 65520 = 1.310.400, minore di 2²⁴: in virgola mobile a 32 bit è esatta | `UINT`: andrebbe in overflow. `UDINT`: corretto, ma con più conversioni |
| Registri `UINT` nella scala dell'ADC | Un registro per valore, nessun problema di ordine delle parole | `REAL` in volt: due registri per valore |
| Media e deviazione standard arrotondate | Errore massimo di 0,5 unità, 1/32 del passo dell'ADC | Scalare per 10 o per 100: un fattore in più da documentare e ricordare |
| `%MW` come holding register | Memoria interna, separata da ingressi e uscite | `%QW`: sono le uscite fisiche |
| Un solo `PROGRAM` diviso in sezioni | Dà la suddivisione logica chiesta dalla Fase 3 con la struttura minima | Più function block: utili per il riuso, qui non necessario |
| `TestMode` con sequenza in memoria | Sequenza esatta e ripetibile, come l'area di memoria dedicata ammessa dal §2.2. L'ingresso fisico resta la sorgente normale | Produrre 20 livelli a mano: non ripetibile |
| Client in Python | Ammesso dalla Fase 4; serve anche a registrare le prove | SCADA: più complesso |

### Interpretazioni della specifica

- **Numero di variabili.** Il §3 parla di "almeno tre informazioni", ma la tabella ne elenca cinque: si esportano **tutte e cinque**.
- **Ingresso.** Il §2 ammette un ingresso emulato in memoria, il §5 chiede un ingresso fisico: si usa l'**ingresso fisico**. La sequenza in memoria serve solo al Test 3.

## 9. Limiti noti

- L'ADC dell'ESP32 non è lineare vicino agli estremi: la conversione in volt è **nominale**. Lo scostamento sarà misurato nel Test 1 con il multimetro.
- Dopo ogni cambio di `TestMode` servono 2 s perché il buffer contenga solo campioni della nuova sorgente.
- Il sistema non è hard real-time (sezione 4).
- Modbus TCP non prevede autenticazione né cifratura: il sensore va usato in una rete locale fidata.

## 10. Riferimenti

- Specifica del Progetto 14, corso PLC e SCADA, Prof. Stefano Rinaldi.
