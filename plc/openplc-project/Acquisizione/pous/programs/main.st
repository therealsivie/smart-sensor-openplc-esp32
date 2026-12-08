PROGRAM main
VAR
	AI_Raw : uint AT %IW0; (* Potenziometro su GPIO34 (ADC1): 12 bit x 16 = 0..65520 *)
	Sample : uint; (* Campione letto dal programma a ogni ciclo *)
	Cycles : udint; (* Cicli eseguiti: con il task a 100 ms cresce di 10 al secondo *)
END_VAR

(* Primo programma di acquisizione (Fase 2 della traccia): verifica soltanto che
   il Soft PLC giri sulla scheda, che il ciclo sia periodico e che l'ingresso
   analogico venga letto. Niente elaborazione, niente Modbus e niente rete: le due
   variabili si osservano con il debugger dell'Editor via USB.
   Sample copia AI_Raw perché nel debugger si vede il valore che il programma ha
   davvero usato nel ciclo: il firmware aggiorna %IW0 prima di ogni ciclo, quindi
   girando il trimmer Sample deve passare da circa 0 a circa 65520.
   Cycles misura il periodo: letto due volte a 10 s di distanza deve crescere di
   circa 100. È udint perché un uint (massimo 65535) tornerebbe a zero dopo circa
   1,8 ore; un udint dopo più di 13 anni. *)
Sample := AI_Raw;
Cycles := Cycles + 1;

END_PROGRAM