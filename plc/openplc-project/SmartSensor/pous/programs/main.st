PROGRAM main
VAR
	AI_Raw : uint AT %IW0; (* Tensione del trimmer, GPIO34 *)
	Led_OUT : uint AT %QW0; (* LED su GPIO25 (DAC1): mostra la media mobile *)
	LastSample : uint AT %MW0; (* HR1: ultimo campione (ADC o sequenza di test), prima del filtraggio *)
	MeanValue : uint AT %MW1; (* HR2: media mobile sugli ultimi 20 campioni *)
	StdDev : uint AT %MW2; (* HR3: deviazione standard sugli ultimi 20 campioni *)
	MaxValue : uint AT %MW3; (* HR4: massimo sugli ultimi 20 campioni *)
	MinValue : uint AT %MW4; (* HR5: minimo sugli ultimi 20 campioni *)
	TestMode : uint AT %MW5; (* HR6: scritto dal client, 1 = sequenza di test (Test 3), altro = ADC *)
	(* Sequenza del Test 3: da 1000 a 20000 a passi di 1000, in ordine mescolato.
	   Il primo elemento non è né il minimo né il massimo, così il test prova davvero
	   le due ricerche, che partono da Buffer[0]. Valori attesi: media 10500,
	   deviazione standard 5916 (divisore n-1; con divisore n sarebbe 5766),
	   massimo 20000, minimo 1000. *)
	TestSeq : ARRAY[0..19] OF UINT := [11000, 4000, 17000, 8000, 1000, 14000, 20000, 6000, 12000, 3000,
	                                   18000, 9000, 15000, 2000, 7000, 19000, 5000, 13000, 10000, 16000];
	Sample : uint;
	Buffer : ARRAY[0..19] OF UINT; (* Ultimi 20 campioni (finestra circolare) *)
	Index : int := 0;
	Count : int := 0;
	Sum : real;
	Mean : real;
	Variance : real;
	Sigma : real;
	MaxV : uint;
	MinV : uint;
	i : int;
END_VAR

(* Periodo di campionamento 100 ms = intervallo del task: un campione per ciclo.
   Il segnale è un potenziometro mosso a mano (pochi Hz), quindi 10 Hz bastano.
   La finestra di 20 campioni dura 2 s, molto più dei circa 0,3-0,5 s di una
   rotazione a mano: nel Test 2 l'ingresso si comporta come un gradino vero. *)

(* Test 3: con TestMode = 1 il campione viene da TestSeq invece che dall'ADC.
   La sequenza sta in memoria, quindi è esatta e ripetibile: la traccia ammette
   un'"area di memoria dedicata" (par. 2.2). TestSeq usa lo stesso Index del buffer:
   dopo 20 cicli (2 s) il buffer coincide con la sequenza, senza un contatore in più.
   Solo il valore 1 attiva il test: qualunque altro valore lascia l'ADC. *)
IF TestMode = 1 THEN
    Sample := TestSeq[Index];
ELSE
    Sample := AI_Raw;
END_IF;
Buffer[Index] := Sample;

Index := Index + 1;
IF Index >= 20 THEN
    Index := 0;
END_IF;

IF Count < 20 THEN
    Count := Count + 1;
END_IF;

(* Massimo e minimo nello stesso ciclo della somma: leggono gli stessi campioni,
   quindi basta una scansione del buffer. Si parte da Buffer[0] e non da valori
   sentinella come 0 e 65535: Count vale almeno 1 e il buffer si riempie dalla
   posizione 0, quindi Buffer[0] è sempre un campione vero. Finché i campioni
   sono meno di 20 si usano quelli presenti, come per media e deviazione standard.
   Somma in REAL, come la media e la varianza: al massimo vale 20 x 65520 = 1310400,
   sotto 2^24 = 16777216, e fino a 2^24 un REAL a 32 bit rappresenta ogni intero
   in modo esatto. Ogni somma parziale è quindi esatta, come con un intero. *)
Sum := 0.0;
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

(* Nessun controllo su Count = 0: qui Count vale almeno 1, perché è stato
   incrementato poco sopra nello stesso ciclo. *)
Mean := Sum / INT_TO_REAL(Count);

Variance := 0.0;
FOR i := 0 TO Count - 1 DO
    Variance := Variance + (UINT_TO_REAL(Buffer[i]) - Mean) *
                           (UINT_TO_REAL(Buffer[i]) - Mean);
END_FOR;

IF Count > 1 THEN
    Variance := Variance / INT_TO_REAL(Count - 1);
    Sigma := SQRT(Variance);
ELSE
    Sigma := 0.0;
END_IF;

(* Registri Modbus TCP (slave 1, porta 502): holding register UINT nella scala
   grezza dell'ADC, 0..65520 (12 bit x 16); la conversione in volt la fa il client.
   I valori stanno in %MW, la memoria interna, perché non sono uscite fisiche.
   Il server numera gli holding register prima con i %QW e poi con i %MW
   (servers/modbus.json: qwCount = 1, mwCount = 6): HR0 è il LED, %MW0 è HR1.
   Come Mean e Sigma, anche MaxV e MinV si calcolano a parte e si copiano nei
   registri solo qui: tutti i registri Modbus si scrivono in un solo punto.
   TestMode (HR6) è l'eccezione: il programma lo legge e non lo scrive mai,
   perché il comando arriva dal client.
   LastSample prende Sample e non AI_Raw: in modalità test anche l'ultimo campione
   viene dalla sequenza, così i cinque registri descrivono la stessa finestra. *)
LastSample := Sample;
MeanValue  := REAL_TO_UINT(Mean);
StdDev     := REAL_TO_UINT(Sigma);
MaxValue   := MaxV;
MinValue   := MinV;
(* Il LED segue la media, non l'ultimo campione: a un gradino dell'ingresso la
   luminosità cambia in circa 2 s (20 campioni x 100 ms), così l'effetto del
   filtro si vede a occhio. Il LED è su GPIO25, cioè sul DAC (8 bit): si accende
   solo oltre la sua soglia (circa 1,8 V), quindi è un'indicazione, non una misura. *)
Led_OUT    := MeanValue;

END_PROGRAM