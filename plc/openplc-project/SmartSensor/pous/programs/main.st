PROGRAM main
VAR
	AI_Raw : uint AT %IW0; (* Ingresso ADC *)
	Led_OUT : uint AT %QW0; (* LED su GPIO25 (DAC1): mostra la media mobile *)
	MB_Last : uint AT %QW1; (* ultimo valore *)
	MB_Media : uint AT %QW2; (* media mobile *)
	MB_DevStd : uint AT %QW3; (* deviazione standard *)
	Buffer : ARRAY[0..19] OF UINT; (* Buffer per media mobile *)
	Index : int := 0;
	Count : int := 0;
	Somma : udint := 0;
	Media : real;
	Varianza : real;
	DevStd : real;
	i : int;
END_VAR

(* Periodo di campionamento 100 ms = intervallo del task: un campione per ciclo.
   Il segnale è un potenziometro mosso a mano (pochi Hz), quindi 10 Hz bastano.
   La finestra di 20 campioni dura 2 s, molto più dei circa 0,3-0,5 s di una
   rotazione a mano: nel Test 2 l'ingresso si comporta come un gradino vero. *)
Buffer[Index] := AI_Raw;

Index := Index + 1;
IF Index >= 20 THEN
    Index := 0;
END_IF;

IF Count < 20 THEN
    Count := Count + 1;
END_IF;

Somma := 0;
FOR i := 0 TO Count - 1 DO
    Somma := Somma + UINT_TO_UDINT(Buffer[i]);
END_FOR;

(* Nessun controllo su Count = 0: qui Count vale almeno 1, perché è stato
   incrementato poco sopra nello stesso ciclo. *)
Media := UDINT_TO_REAL(Somma) / INT_TO_REAL(Count);

Varianza := 0.0;
FOR i := 0 TO Count - 1 DO
    Varianza := Varianza + (UINT_TO_REAL(Buffer[i]) - Media) * 
                           (UINT_TO_REAL(Buffer[i]) - Media);
END_FOR;

IF Count > 1 THEN
    Varianza := Varianza / INT_TO_REAL(Count - 1);
    DevStd := SQRT(Varianza);
ELSE
    DevStd := 0.0;
END_IF;

MB_Last   := AI_Raw;
MB_Media  := REAL_TO_UINT(Media);
MB_DevStd := REAL_TO_UINT(DevStd);
(* Il LED segue la media, non l'ultimo campione: a un gradino dell'ingresso la
   luminosità cambia in circa 2 s (20 campioni x 100 ms), così l'effetto del
   filtro si vede a occhio. Il LED è su GPIO25, cioè sul DAC (8 bit): si accende
   solo oltre la sua soglia (circa 1,8 V), quindi è un'indicazione, non una misura. *)
Led_OUT   := MB_Media;

END_PROGRAM