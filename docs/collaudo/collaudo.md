# Collaudo (Fase 5)

Prove eseguite sull'ESP32 WROOM con il programma `SmartSensor` (task da 100 ms,
finestra di 20 campioni), letto in rete con `client/client.py` (Modbus TCP, slave 1,
porta 502). I valori sono in scala grezza 0..65520; volt = grezzo × 3,3 / 65520.

## T1 – Acquisizione analogica

La traccia chiede di applicare almeno tre livelli diversi del segnale e di verificare
la variazione di `LastSample`. La prova è in due versioni: T1-B usa solo livelli
noti per costruzione, T1-A aggiunge il multimetro come riferimento indipendente.

### T1-B – Tre livelli senza multimetro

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
| Fine corsa basso | 2–10 s | 71 | 0 | 0..0 | 0,000 |
| Metà corsa, a occhio | 15–25 s | 99 | 29565 | 28768..29952 | 1,489 |
| Fine corsa alto | 30–58 s | 277 | 65520 | 65520..65520 | 3,300 |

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

## T2 – Filtro a media mobile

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

- Nei tre tratti costanti (0–11,5 s, 14,5–33,5 s e 36,5–59 s; 113, 188 e 224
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
  mostra il T1-B: nel tratto a metà corsa (15–25 s di `t1b.csv`) `LastSample` varia
  fra 28768 e 29952, cioè 1184 grezzi, mentre `MeanValue` resta fra 29506 e 29589,
  cioè 83 grezzi.

## T3 – Calcolo con una sequenza nota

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
