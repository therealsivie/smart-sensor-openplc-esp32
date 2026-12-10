# Collaudo (Fase 5)

Prove eseguite sull'ESP32 WROOM con il programma `SmartSensor` (task da 100 ms,
finestra di 20 campioni), letto in rete con `client/client.py` (Modbus TCP, slave 1,
porta 502). I valori sono in scala grezza 0..65520; volt = grezzo × 3,3 / 65520.

## T1 - Acquisizione analogica

La traccia chiede di applicare almeno tre livelli diversi del segnale e di verificare
la variazione di `LastSample`. La prova è in due versioni: T1-B usa solo livelli
noti per costruzione, T1-A aggiunge il multimetro come riferimento indipendente.

### T1-B - Tre livelli senza multimetro

**Data:** 2026-12-09 · **Evidenza:** [`t1b.csv`](t1b.csv) (registrazione di `monitor`,
567 letture in 58 s), [`t1b.png`](t1b.png)

**Scopo.** Verificare che `LastSample` segua il trimmer su tre livelli: i due fine
corsa, con il cursore su GND e su 3V3, e un punto intermedio.

**Procedura.** `python client/client.py monitor 192.168.3.121 --csv docs/collaudo/t1b.csv`
per 60 s. Trimmer tenuto circa 10 s a fine corsa basso, circa 10 s a metà corsa (a
occhio), poi a fine corsa alto fino al termine. In tabella ci sono le medie dei tratti
piatti, presi quando la finestra contiene già solo campioni del nuovo livello.

**Esito: superato.**

| Livello | Tratto | Letture | `LastSample` medio | Escursione | Volt nominali |
|---|---|---|---|---|---|
| Fine corsa basso | 2-10 s | 71 | 0 | 0..0 | 0,000 |
| Metà corsa, a occhio | 15-25 s | 99 | 29565 | 28768..29952 | 1,489 |
| Fine corsa alto | 30-58 s | 277 | 65520 | 65520..65520 | 3,300 |

- `LastSample` cresce con il trimmer sui tre livelli, come chiede la traccia.
- Agli estremi la lettura è esattamente 0 e 65520, senza rumore: sono i limiti del
  convertitore, che non va sotto 0 né sopra 4095 × 16 = 65520, quindi il rumore viene
  tagliato. Per questo 65520 dice che la tensione ha raggiunto il fondo scala, non
  che vale 3,300 V: i volt in tabella sono la conversione nominale. Il confronto con
  una tensione misurata è il T1-A.
- Il livello intermedio non è la metà esatta perché la posizione è presa a occhio:
  a questa versione della prova basta un livello compreso tra i due estremi.
- A metà corsa la deviazione standard calcolata dal PLC sulla finestra vale in media
  82 grezzi (circa 4 mV). Il disturbo più ampio è un singolo campione a 28768, a
  24,7 s, circa 800 grezzi sotto il livello.
- Il grafico mostra già il comportamento del filtro verificato dal T2: durante le
  rotazioni il massimo della finestra sale subito, il minimo solo dopo circa 2 s, e
  la deviazione standard ha un picco che si annulla quando la finestra contiene solo
  il nuovo livello.
- Il client ha letto in media 9,7 volte al secondo, senza errori di comunicazione.

### T1-A - Tre livelli col multimetro

**Data:** 2026-12-10 · **Evidenza:** [`t1a-1.csv`](t1a-1.csv), [`t1a-2.csv`](t1a-2.csv),
[`t1a-3.csv`](t1a-3.csv) (una registrazione di `monitor` per livello, circa 10 s e
105-107 letture ciascuna)

**Scopo.** Confrontare la tensione letta dal PLC con quella misurata da uno strumento
indipendente, su tre livelli: circa 0,5, 1,65 e 2,5 V.

**Strumento.** Multimetro Duratool D03144 in tensione continua, portata 20 V. Dal
manuale: risoluzione 10 mV, accuratezza ±(0,8 % della lettura + 5 digit), impedenza
d'ingresso 10 MΩ. Sulla portata 20 V i 5 digit valgono 50 mV, quindi l'incertezza va
da ±54 mV a 0,5 V a ±70 mV a 2,5 V.

**Procedura.**

1. Puntali in corto: il display segna 0,00, quindi lo zero dello strumento è a posto.
2. Puntale nero su GND, rosso sul cursore del trimmer (GPIO34). A fine corsa alto il
   cursore è a 3,28 V, la stessa tensione misurata ai capi del trimmer.
3. Per ogni livello: trimmer regolato guardando il display, poi
   `timeout 11 python client/client.py monitor 192.168.3.121 --csv docs/collaudo/t1a-N.csv`,
   poi una seconda lettura del display per controllare che il livello non si fosse
   spostato. I puntali restano collegati durante la registrazione, così multimetro e
   ADC misurano lo stesso punto nello stesso momento. `timeout` interrompe il client
   dopo 11 s; il CSV è scritto riga per riga, quindi la registrazione è completa.
4. In tabella c'è la media di `MeanValue` dal secondo 2 in poi, quando la finestra di
   20 campioni contiene solo campioni del livello (lo stesso criterio del T1-B). Si
   confronta `MeanValue` perché il segnale è fermo e la media di 20 campioni riduce il
   rumore; l'escursione di `LastSample` è nell'ultima colonna. Il display oscillava
   sull'ultima cifra: si prende il punto medio. Errore = letto dal PLC − multimetro.

**Esito: superato, con un errore sistematico da dichiarare.**

| Livello | Multimetro | Letture | `MeanValue` medio | Letto dal PLC | Errore | Incertezza multimetro | Escursione `LastSample` |
|---|---|---|---|---|---|---|---|
| ~0,5 V | 0,49-0,50 V | 85 | 7336 | 0,369 V | −0,126 V | ±0,054 V | 0,281..0,402 V |
| ~1,65 V | 1,64-1,65 V | 86 | 30331 | 1,528 V | −0,117 V | ±0,063 V | 1,520..1,534 V |
| ~2,5 V | 2,49-2,50 V | 87 | 47288 | 2,382 V | −0,113 V | ±0,070 V | 2,377..2,388 V |

- L'errore supera l'incertezza del multimetro a tutti e tre i livelli: anche al limite
  della tolleranza il PLC legge almeno 43 mV in meno. Non viene quindi dallo
  strumento, ma dall'acquisizione sull'ESP32.
- L'errore è quasi costante, da −126 a −113 mV. La retta per i tre punti è
  letto ≈ 1,006 × misurato − 0,128 V, con scarti sotto 1 mV: il PLC legge circa
  0,13 V in meno su tutto il tratto. La pendenza, lo 0,6 % sopra 1, sta dentro lo
  0,8 % di tolleranza del multimetro e non si può attribuire all'ADC. L'ADC non è
  tarato e la taratura è fuori dallo scopo del progetto: l'errore resta un limite
  dichiarato.
- Estremi. La retta arriva a 0 grezzi a circa 0,13 V: sotto quella tensione l'ADC
  legge 0, coerente con lo 0 pulito del fine corsa basso nel T1-B. A fine corsa alto
  il cursore è a 3,28 V e la retta prevederebbe circa 3,17 V (62980 grezzi), ma il
  T1-B ha letto 65520, il fondo scala: tra 2,5 e 3,28 V la caratteristica si stacca
  dalla retta. È la non linearità dell'ADC vicino agli estremi; nel tratto misurato,
  da 0,5 a 2,5 V, i tre punti stanno su una retta.
- Rumore. Al primo livello `LastSample` ha picchi isolati fino a 88 mV sotto il
  livello e 33 mV sopra, e la deviazione standard della finestra vale in media 7 mV.
  Al secondo e al terzo l'escursione resta entro ±8 mV e la deviazione standard
  media è 3 mV. La causa dei picchi non è stata indagata. `MeanValue` li riduce: al
  primo livello resta tra 0,365 e 0,371 V.
- Nel primo livello, per circa 1,7 s, la finestra conteneva ancora campioni presi
  prima dell'avvio della registrazione: il minimo valeva 0 e `MeanValue` circa 6800.
  Per questo il confronto parte dal secondo 2 in tutte e tre le registrazioni.
- Dopo ogni registrazione il display segnava lo stesso valore di prima, con la
  stessa oscillazione sull'ultima cifra (±5 mV), piccola rispetto all'errore.

## T2 - Filtro a media mobile

**Data:** 2026-12-10 · **Evidenza:** [`t2.csv`](t2.csv) (registrazione di `monitor`,
584 letture in 59 s), [`t2.png`](t2.png)

**Scopo.** La traccia chiede di applicare un segnale costante e poi una variazione a
gradino, verificando l'evoluzione dell'uscita filtrata. Si verifica che `MeanValue`
passi da un livello all'altro con la rampa prevista e lo raggiunga quando la finestra
contiene solo campioni nuovi.

**Atteso.** In un gradino da A a B ogni ciclo sostituisce nella finestra un campione A
con un campione B, quindi la media cambia di (B − A) / 20 per ciclo: una rampa
lineare. Il primo campione al nuovo livello è già nella finestra, quindi la media
arriva a B dopo altri 19 cicli, cioè 1,9 s. Il massimo (in salita) e il minimo (in
discesa) cambiano invece subito, perché basta un campione. La deviazione standard ha
un picco quando la finestra è divisa fra i due livelli e torna a 0 con la media: per
un gradino ideale da 0 a 65520, con 10 campioni per parte, vale
32760 × √(20/19) = 33611 grezzi, circa 1,69 V.

**Procedura.** `python client/client.py monitor 192.168.3.121 --csv docs/collaudo/t2.csv`
per 60 s. Trimmer fermo a fine corsa basso per circa 12 s, ruotato di colpo a fine
corsa alto, tenuto fermo circa 20 s, riportato di colpo a fine corsa basso e tenuto
fermo fino al termine. Si usano i fine corsa perché a mano sono gli unici livelli
raggiungibili in modo rapido e ripetibile, e perché lì il segnale non ha rumore
(T1-B): la rampa si legge campione per campione.

**Esito: superato.**

| Evento | Salita, 0 → 65520 | Discesa, 65520 → 0 |
|---|---|---|
| Primo campione cambiato | 11,785 s (7200) | 33,787 s (55776) |
| `LastSample` al nuovo livello | 12,078 s | 34,098 s |
| Massimo (salita) o minimo (discesa) al nuovo livello | 12,078 s | 34,098 s |
| Picco della deviazione standard | 32104 (1,617 V) a 12,904 s | 31892 (1,606 V) a 34,887 s |
| `MeanValue` al nuovo livello, con minimo (salita) o massimo (discesa) | 14,023 s | 35,989 s |
| Ritardo fra `LastSample` e `MeanValue` al nuovo livello | 1,95 s (attesi 1,9) | 1,89 s (attesi 1,9) |
| Transitorio totale dal primo campione cambiato | 2,24 s | 2,20 s |

- Nei tre tratti costanti (0-11,5 s, 14,5-33,5 s e 36,5-59 s; 113, 188 e 224
  letture) ultimo campione e media coincidono con il livello e la deviazione standard
  è 0.
- La media cambia di 3276 grezzi = 65520 / 20 (0,165 V) per ciclo: è la rampa
  lineare attesa, visibile in `t2.png`. Alcuni passi letti valgono 6552, cioè due
  cicli: il client (9,9 letture al secondo, senza errori) non è sincronizzato con il
  task del PLC, quindi a volte due letture cadono nello stesso ciclo e danno valori
  identici, a volte fra due letture passano due cicli.
- Per lo stesso motivo il CSV non contiene un campione della salita. Fra 11,893 s e
  12,078 s la media passa da 1539 a 7706: 7706 × 20 − 7200 − 23584 − 65520 = 57816
  è il campione intermedio non letto. La rotazione a mano è quindi durata 3 cicli,
  circa 0,3 s, come in discesa (55776, 43312, 11296, poi 0).
- Il transitorio totale è la rotazione più i 19 cicli della finestra:
  0,3 + 1,9 = 2,2 s, come misurato. Lo scarto fra ritardo misurato e atteso resta
  entro la risoluzione del client, circa 0,1 s.
- I picchi della deviazione standard sono circa il 95% del valore teorico del
  gradino ideale (1,69 V): i campioni intermedi della rotazione stanno fra i due
  livelli e riducono la dispersione della finestra.
- Massimo e minimo confermano la finestra mobile: uno reagisce al primo campione
  nuovo, l'altro solo quando esce l'ultimo campione vecchio, nello stesso istante in
  cui la media raggiunge il nuovo livello.
- Ai fine corsa non c'è rumore, quindi questa prova non mostra il livellamento. Lo
  mostra il T1-B: nel tratto a metà corsa (15-25 s di `t1b.csv`) `LastSample` varia
  fra 28768 e 29952, cioè 1184 grezzi, mentre `MeanValue` resta fra 29506 e 29589,
  cioè 83 grezzi.

## T3 - Calcolo con una sequenza nota

**Data:** 2026-12-08 · **Evidenza:** [`t3.txt`](t3.txt) (output del client, non modificato)

**Scopo.** Verificare media, deviazione standard, massimo e minimo su dati di cui il
risultato è noto in anticipo, indipendentemente dal rumore dell'ADC.

**Procedura.** `python client/client.py t3 192.168.3.121`. Il client scrive
`TestMode = 1` (HR6): il programma prende i campioni dalla sequenza `TestSeq`
(1000..20000 a passi di 1000, mescolati) invece che dall'ADC. Attende 3 s, perché la
finestra si riempie in 2 s, poi legge 5 volte a 0,5 s di distanza, coprendo un giro
intero del buffer, e confronta con i valori attesi calcolati in Python in doppia
precisione. Alla fine riscrive `TestMode = 0`, anche in caso di errore.

**Esito: superato.**

| Grandezza | Atteso | Letto (5 letture su 5) | Scarto |
|---|---|---|---|
| Media | 10500,00 | 10500 | 0 |
| Deviazione standard (n−1) | 5916,08 | 5916 | −0,08 |
| Massimo | 20000 | 20000 | 0 |
| Minimo | 1000 | 1000 | 0 |

- Lo scarto della deviazione standard è solo l'arrotondamento all'intero del
  registro: è sotto la tolleranza di 1 unità.
- I valori non cambiano tra le letture, mentre `LastSample` sì (6000, 2000, 11000,
  20000, 15000): la finestra contiene sempre tutta la sequenza, in ordine diverso.
  Questo conferma che il buffer circolare sovrascrive un campione per volta senza
  perderne.
- Il valore 5916 distingue il divisore n−1 da n, che darebbe 5766.
- Dopo la prova una lettura con `monitor` ha mostrato `TestMode = 0` e valori di
  nuovo intorno a 32000, cioè il trimmer a metà corsa: il sensore è tornato
  sull'ADC.

## T4 - Comunicazione Modbus TCP

**Data:** 2026-12-10 · **Evidenza:** [`t4.txt`](t4.txt) (output del client, convertito
da cp1252 a UTF-8 senza modificarne il contenuto)

**Scopo.** La traccia chiede di collegare un client Modbus TCP e di verificare che le
variabili siano accessibili, correttamente codificate e aggiornate durante il
funzionamento. La traccia parla di tre variabili; il programma ne esporta cinque e la
prova le verifica tutte, più `TestMode`.

**Atteso.**

- *Accessibili.* I sei registri HR1..HR6 (`%MW0..5`) si leggono da un PC in rete con
  una sola richiesta FC03, senza l'ambiente di programmazione; `TestMode` si scrive
  con FC06.
- *Codificati.* Con il trimmer a fine corsa alto l'ADC è saturo, quindi i valori sono
  noti esattamente: 65520 per ultimo campione, media, massimo e minimo, 0 per la
  deviazione standard. Letto come intero con segno, 65520 sarebbe −16. Con
  `TestMode = 1` i registri devono dare le statistiche della sequenza del T3 (10500,
  5916, 20000, 1000): sono quattro valori diversi, quindi uno scambio di registri si
  vedrebbe.
- *Aggiornati.* `LastSample` cambia a ogni ciclo, con periodo medio di 100 ms ±1%;
  uscendo dalla sequenza tutte le statistiche tornano ai valori dell'ADC.

**Procedura.** Trimmer a fine corsa alto, non toccato durante la prova.
`python client/client.py t4 192.168.3.121` esegue tre fasi:

1. *A*: una lettura con `TestMode = 0`, confrontata con i valori a riposo.
2. *B*: scrive `TestMode = 1`, attende 3 s e legge ogni 100 ms per 20 s. Ogni lettura
   deve dare le statistiche della sequenza (scarto al massimo di 1), un `LastSample`
   della sequenza e `TestMode = 1`. I cicli del PLC si contano dalla posizione di
   `LastSample` nella sequenza: i 20 valori sono tutti diversi, quindi fra due letture
   sono passati (nuova − vecchia) mod 20 cicli. Il periodo è il tempo fra la prima e
   l'ultima lettura diviso i cicli contati. Il conteggio è univoco solo se fra due
   letture passano meno di 2 s, il giro della sequenza: il limite è 1,5 s.
3. *C*: scrive `TestMode = 0`, attende 3 s e ripete la lettura della fase A.

Alla fine `TestMode` vale 0 anche in caso di errore. La tolleranza dell'1% sul periodo
è il doppio dell'errore massimo di misura: l'istante di una lettura è noto a meno di un
ciclo, cioè 1 ciclo su circa 200.

**Esito: superato** (al secondo tentativo, vedi osservazioni).

| HR | PLC | Variabile | Fase A | Fase C | Volt | Atteso |
|---|---|---|---|---|---|---|
| 1 | `%MW0` | `LastSample` | 65520 | 65520 | 3,300 | 65520 |
| 2 | `%MW1` | `MeanValue` | 65520 | 65520 | 3,300 | 65520 |
| 3 | `%MW2` | `StdDev` | 0 | 0 | 0,000 | 0 |
| 4 | `%MW3` | `MaxValue` | 65520 | 65520 | 3,300 | 65520 |
| 5 | `%MW4` | `MinValue` | 65520 | 65520 | 3,300 | 65520 |
| 6 | `%MW5` | `TestMode` | 0 | 0 | - | 0 |

| Fase B | Misurato | Atteso |
|---|---|---|
| Letture fuori norma | 0 su 198 | 0 |
| Cicli contati | 199 in 19,920 s | circa 200 |
| Periodo medio | 100,10 ms (+0,1%) | 100 ms ±1% |
| Intervallo massimo fra due letture | 0,312 s | al massimo 1,5 s |

- Tutti i registri sono accessibili da un client che usa solo Modbus TCP: una
  richiesta FC03 li legge insieme, una FC06 scrive `TestMode`.
- La codifica è quella dichiarata: 65520 arriva come intero senza segno, e ogni
  statistica della sequenza arriva nel proprio registro, quindi l'ordine HR1..HR5 =
  `%MW0..4` corrisponde alla mappa.
- In fase B `LastSample` cambia a ogni ciclo e le statistiche restano quelle della
  sequenza in tutte le 198 letture. In fase C media, deviazione standard, massimo e
  minimo tornano ai valori dell'ADC: si aggiornano tutti i registri, non solo
  `LastSample`.
- Il periodo misurato si scosta dello 0,1% da quello del task, meno dell'errore di
  misura (0,5%). Il firmware fissa le scadenze dei cicli (`last_run += scan_cycle`),
  quindi il ritardo di un ciclo non si somma ai successivi.
- Cicli fra due letture: 1 per 137 volte, 0 per 30, 2 per 29, 4 per 1. Client e PLC
  hanno quasi lo stesso periodo ma non sono sincronizzati (come nel T2): a volte due
  letture cadono nello stesso ciclo, a volte fra due letture ne passano due. L'unico
  intervallo di 4 cicli (0,312 s) è un ritardo del client o della rete, ben sotto il
  limite.
- *Primo tentativo, non superato a causa di un reset manuale.* Il client non ha trovato
  l'ESP32 per circa 18 s, poi si è collegato e ha superato la fase A. A prova in corso
  è stato premuto il pulsante di reset della scheda: durante la fase B l'ESP32 ha
  chiuso la connessione (WinError 10054) e il client non ha potuto riscrivere
  `TestMode = 0`, e lo ha segnalato. Una lettura successiva ha trovato `TestMode = 0`
  invece dell'1 scritto dal client, coerente con il riavvio: al riavvio i registri
  `%MW` ripartono da 0, quindi il sensore era già tornato sull'ADC. Dopo il reset,
  senza altri interventi, 60 s di sola lettura ogni 100 ms con `TestMode = 0` hanno
  dato 407 letture su 407 senza errori, e il secondo tentativo, identico al primo, è
  stato superato.

## T5 - Verifica del funzionamento integrato

**Data:** 2026-12-10 · **Evidenza:** [`t5.csv`](t5.csv) (registrazione di `monitor`,
628 letture in 63 s), [`t5.png`](t5.png), [`t5-terminale.png`](t5-terminale.png)
(schermata del client a fine registrazione)

**Scopo.** La traccia chiede un test completo, "dall'acquisizione del segnale
analogico alla visualizzazione dei valori sul client Modbus TCP", documentato con
tabelle, screenshot e grafici. Le prove precedenti verificano un tratto della catena
per volta; qui la si percorre tutta in una sola sessione: trimmer → GPIO34 → ADC →
`SmartSensor` → registri `%MW` → Modbus TCP → client sul PC. Il movimento del trimmer
ripete i casi già provati, aggiunge una rotazione lenta e, nel tratto fermo, usa il
multimetro come riferimento indipendente.

**Atteso.**

- *Segnale fermo:* `MeanValue` al livello del segnale, deviazione standard di pochi mV
  (T1).
- *Rotazione lenta:* a velocità costante il segnale è una rampa, e la media di 20
  campioni vale quanto il campione al centro della finestra, preso 9,5 cicli prima:
  `MeanValue` segue `LastSample` con circa 0,95 s di ritardo. La deviazione standard
  non misura più il rumore: per 20 campioni equidistanti di passo d vale
  d × √35 = 5,916 × d, la stessa relazione della sequenza del T3 (passo 1000, 5916).
- *Rotazione rapida:* il comportamento a gradino del T2, con `MeanValue` al nuovo
  livello 1,9 s dopo il primo campione al nuovo livello.
- *Multimetro:* l'errore del T1-A, circa −0,12 V.

**Procedura.** `python client/client.py monitor 192.168.3.121 --csv docs/collaudo/t5.csv`
in una finestra PowerShell, unico client collegato all'ESP32: CSV e schermata vengono
dalla stessa sessione.

1. Trimmer a fine corsa basso per circa 12 s.
2. Rotazione lenta fino a fine corsa alto, in circa 17 s.
3. Fermo a fine corsa alto per circa 12 s.
4. Rotazione rapida verso metà corsa, poi fermo fino al termine.
5. Nel tratto fermo, puntale nero su GND e rosso sul cursore, come nel T1-A: il
   display segnava 1,66-1,67 V.
6. Ctrl+C per fermare il client, poi schermata della finestra (Win+Maiusc+S).
7. Grafico con `python client/client.py grafico docs/collaudo/t5.csv --png docs/collaudo/t5.png`.

**Esito: superato, con l'errore sistematico già dichiarato nel T1-A.**

| Tratto | Tempo | Letture | Comportamento |
|---|---|---|---|
| Fine corsa basso | 0-11,6 s | 116 | Tutti i registri a 0 |
| Rotazione lenta | 11,7-28,2 s | 165 | `MeanValue` segue `LastSample` con 0,6-1,0 s di ritardo; deviazione standard fino a 5774 (0,291 V) |
| Fine corsa alto | 28,3-40,6 s | 123 | `LastSample` a 65520 da 28,27 s; `MeanValue` a 65520 da 30,21 s, con deviazione standard 0 |
| Rotazione rapida | 40,6-44,5 s | 38 | In due tempi, 3,30 → 1,74 → 1,55 V; deviazione standard fino a 15179 (0,765 V); `MeanValue` stabile da 44,24 s |
| Fermo a metà corsa | 44,5-63,2 s | 186 | `MeanValue` fra 1,546 e 1,552 V, `LastSample` fra 1,483 e 1,574 V |

Ritardo di `MeanValue` nella rotazione lenta: tempo fra l'istante in cui `LastSample`
supera un livello e quello in cui lo supera `MeanValue`.

| Livello | Volt | Ritardo |
|---|---|---|
| 10000 | 0,504 V | 0,92 s |
| 20000 | 1,007 V | 0,62 s |
| 30000 | 1,511 V | 0,80 s |
| 40000 | 2,015 V | 0,85 s |
| 50000 | 2,518 V | 0,92 s |
| 60000 | 3,022 V | 1,01 s |

Confronto col multimetro nel tratto fermo, con gli stessi criteri del T1-A:

| Multimetro | Letture | `MeanValue` medio | Letto dal PLC | Errore | Incertezza multimetro | Previsto dalla retta del T1-A | Escursione `LastSample` |
|---|---|---|---|---|---|---|---|
| 1,66-1,67 V | 186 | 30765 | 1,550 V | −0,115 V | ±0,063 V | 1,547 V | 1,483..1,574 V |

- La catena funziona da un capo all'altro. Il client, che usa solo Modbus TCP, ha
  seguito il trimmer in tutti i tratti: 9,9 letture al secondo, al massimo 0,218 s fra
  due letture, nessun errore di comunicazione. `TestMode` è rimasto 0 per tutta la
  prova. Le 31 righe visibili in `t5-terminale.png`, da 60,22 a 63,18 s, coincidono con
  le ultime righe del CSV (l'ultima: 30752, 30786, 60, 30896, 30720).
- Rotazione lenta. Il ritardo misurato va da 0,62 a 1,01 s, intorno agli 0,95 s
  attesi. Lo scarto viene dalla rotazione a mano, che non ha velocità costante: intorno
  a 22-23 s rallenta quasi fino a fermarsi, fra 26 e 28 s accelera. Il valore di
  0,95 s vale solo se la rampa è uniforme lungo tutta la finestra di 2 s.
- Nella rotazione lenta la deviazione standard misura la velocità del trimmer, non il
  rumore. A 28,16 s, ultima lettura prima della saturazione, vale 5774 grezzi, cioè
  d = 5774 / 5,916 = 976 grezzi per ciclo, 0,49 V/s: il tratto più veloce. A 27,87 s
  vale 5319, quindi 899 grezzi per ciclo, e nello stesso momento `MeanValue` sale di
  920 grezzi per ciclo. Dopo 28,27 s la finestra contiene anche campioni saturi e la
  relazione non vale più: la deviazione standard sale ancora fino a 6120 (28,37 s),
  poi scende a 0. Il rumore si legge solo a segnale fermo, come nel T1 e nell'ultimo
  tratto di questa prova.
- A fine corsa alto si ripete il T2: `MeanValue` arriva a 65520 1,94 s dopo
  `LastSample` (1,95 s nel T2), e da lì minimo e massimo valgono 65520.
- La rotazione rapida è avvenuta in due tempi. Dopo l'ultima lettura satura (40,55 s)
  il segnale scende in circa 0,5 s a 1,74 V (34464..34672 fino a 42,30 s), poi a
  42,50 s è al livello finale, 1,55 V. Il minimo segue subito ogni campione più basso.
  Il massimo lascia 65520 fra 42,60 e 42,80 s, cioè 2 s dopo l'ultimo campione saturo,
  quando esce dalla finestra. Il picco della deviazione standard è il 96% di quello di
  un gradino ideale da 3,30 a 1,74 V (15882 grezzi): come nel T2, i campioni intermedi
  riducono la dispersione. `MeanValue` è stabile da 44,24 s, 1,9 s dopo l'ultimo
  movimento: il transitorio dura la rotazione, circa 1,7 s, più i 19 cicli della
  finestra.
- Il minimo mostra anche un campione che il client non ha letto: a 41,47 s scende a
  33504, un valore che non compare mai in `LastSample`, circa 50 mV sotto il livello
  di quel momento. Come nel T2, il client non è sincronizzato con il task, ma le
  statistiche del PLC usano tutti i campioni.
- Tratto fermo. `LastSample` ha un'escursione di 91 mV, `MeanValue` di 6 mV. Quasi
  tutta l'escursione viene da cinque picchi isolati di un solo campione (a 47,55,
  49,56, 50,38, 54,27 e 57,44 s), al massimo 67 mV sotto e 24 mV sopra il livello;
  senza i picchi `LastSample` resta fra −7 e +10 mV dal livello. La deviazione
  standard vale in media 110 grezzi (5,5 mV), al massimo 322 (16,2 mV), e resta sopra
  100 da 47,55 a 59,40 s, finché i picchi sono nella finestra. Come al primo livello
  del T1-A, la causa dei picchi non è stata indagata; l'istante in cui sono stati
  appoggiati i puntali non è stato annotato.
- Confronto col multimetro. L'errore, −0,115 V, supera l'incertezza dello strumento ed
  è nell'intervallo del T1-A (da −0,113 a −0,126 V). La retta del T1-A prevede
  1,547 V per 1,665 V misurati: il valore letto se ne discosta di 2-3 mV, meno della
  risoluzione del display. Rispetto al secondo livello del T1-A il multimetro è salito
  di 20 mV (da 1,645 a 1,665 V) e il PLC di 22 mV (da 1,528 a 1,550 V). L'errore
  sistematico si ripete quindi in una sessione diversa, e il PLC segue lo spostamento
  misurato dal multimetro.
