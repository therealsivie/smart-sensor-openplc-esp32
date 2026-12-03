(* Fase 2 della traccia: programma minimo che verifica la sola catena di acquisizione, potenziometro -> ADC -> variabile PLC -> Modbus, prima di aggiungere l'elaborazione. *)

PROGRAM main
  VAR
    (* Ingresso fisico GPIO34: 12 bit x 16 = 0..65520 *)
    AI_Raw     AT %IW0 : UINT;

    (* Holding register 0: rende il campione leggibile da un client *)
    LastSample AT %MW0 : UINT;
  END_VAR

(* Il firmware aggiorna AI_Raw a ogni ciclo: il periodo di campionamento
   coincide quindi con l'intervallo del task, 100 ms *)
LastSample := AI_Raw;

END_PROGRAM
