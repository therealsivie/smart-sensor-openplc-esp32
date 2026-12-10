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
