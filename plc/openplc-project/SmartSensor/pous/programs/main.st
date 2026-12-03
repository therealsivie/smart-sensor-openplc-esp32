(* Smart sensor: acquisisce un segnale analogico, calcola le statistiche degli ultimi 20 campioni e le pubblica via Modbus TCP. *)

PROGRAM main
  VAR
    (* Ingresso fisico GPIO34, letto dal firmware a inizio ciclo: 12 bit x 16 = 0..65520 *)
    AI_Raw     AT %IW0 : UINT;

    (* Holding register Modbus 0..5. UINT: un registro per valore, così il
       client non dipende dall'ordine delle parole *)
    LastSample AT %MW0 : UINT;
    MeanValue  AT %MW1 : UINT;
    StdDev     AT %MW2 : UINT;
    MaxValue   AT %MW3 : UINT;
    MinValue   AT %MW4 : UINT;
    TestMode   AT %MW5 : UINT;    (* unico scritto dal client: 0 = ADC, 1 = sequenza del Test 3 *)

    Buffer : ARRAY[0..19] OF UINT;
    Index  : INT := 0;            (* prossima posizione da scrivere *)
    Count  : INT := 0;            (* campioni validi, al massimo 20 *)

    (* 1000..20000 mescolati: il primo elemento non è né il minimo né il massimo,
       così il Test 3 prova davvero entrambe le ricerche.
       Attesi: media 10500, dev. std 5916 (divisore n-1), max 20000, min 1000 *)
    TestSeq : ARRAY[0..19] OF UINT := [
      11000, 4000, 17000, 8000, 1000, 14000, 20000, 6000, 12000, 3000,
      18000, 9000, 15000, 2000, 7000, 19000, 5000, 13000, 10000, 16000];

    Sample, MaxV, MinV : UINT;
    Sum, Mean, Diff, SumSq, Sigma : REAL;
    i : INT;
  END_VAR

(* 1. ACQUISIZIONE: un campione per ciclo, quindi periodo = task = 100 ms *)
IF TestMode = 1 THEN
  Sample := TestSeq[Index];
ELSE
  Sample := AI_Raw;
END_IF;

(* 2. BUFFER CIRCOLARE: si sovrascrive il campione più vecchio,
   senza spostare gli altri *)
Buffer[Index] := Sample;
Index := Index + 1;
IF Index >= 20 THEN
  Index := 0;
END_IF;
(* Fase iniziale: finché i campioni sono meno di 20 si usano solo quelli presenti.
   Da qui in poi Count >= 1, quindi la media non divide mai per zero *)
IF Count < 20 THEN
  Count := Count + 1;
END_IF;

(* 3. MEDIA, MASSIMO, MINIMO
   Somma in REAL: al massimo 20 x 65520 = 1310400 < 2^24, quindi esatta *)
Sum  := 0.0;
MaxV := Buffer[0];
MinV := Buffer[0];
FOR i := 0 TO Count - 1 DO
  Sum := Sum + UINT_TO_REAL(Buffer[i]);
  IF Buffer[i] > MaxV THEN
    MaxV := Buffer[i];
  END_IF;
  IF Buffer[i] < MinV THEN
    MinV := Buffer[i];
  END_IF;
END_FOR;
Mean := Sum / INT_TO_REAL(Count);

(* 4. DEVIAZIONE STANDARD campionaria (divisore n-1): i 20 campioni sono una
   stima del segnale. Secondo ciclo perché serve la media già calcolata *)
SumSq := 0.0;
FOR i := 0 TO Count - 1 DO
  Diff  := UINT_TO_REAL(Buffer[i]) - Mean;
  SumSq := SumSq + Diff * Diff;
END_FOR;
(* Con un solo campione il divisore n-1 sarebbe zero *)
IF Count > 1 THEN
  Sigma := SQRT(SumSq / INT_TO_REAL(Count - 1));
ELSE
  Sigma := 0.0;
END_IF;

(* 5. PUBBLICAZIONE: unico punto in cui si scrivono i registri Modbus.
   REAL_TO_UINT arrotonda all'intero più vicino: errore massimo 0,5 unità *)
LastSample := Sample;
MeanValue  := REAL_TO_UINT(Mean);
StdDev     := REAL_TO_UINT(Sigma);
MaxValue   := MaxV;
MinValue   := MinV;

END_PROGRAM
