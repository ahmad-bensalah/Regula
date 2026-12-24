// Coordinator of the microgrid (role: coordinator, mission m_dispatch).
//
// It runs the Contract Net through the GridArtifact, drives the logical
// clock, and repairs the organisation when a supplier breaks a commitment:
// the supplier is suspended, pv_backup adopts the producer role in the
// Moise group, and a new round asks for the missing power.

shortfall(50).   // kW to cover
horizon(10).     // ticks in a run
backup(pv_backup).

!start.

+!start
   <- wait_participants;
      ?shortfall(N);
      !cover(N);
      !run_ticks.

// One Contract Net round for Kw kilowatts.
+!cover(Kw) : Kw > 0
   <- .print("call for proposals: ", Kw, " kW");
      open_cfp(Kw);
      close_round(Awarded);
      .print("awarded ", Awarded, " kW");
      wait_confirmations.
+!cover(_).

+!run_ticks : now(T) & horizon(H) & T < H
   <- tick(Missed);
      for ( .member(m(Ag, Kw), Missed) ) {
         !repair(Ag, Kw);
      };
      !run_ticks.
+!run_ticks
   <- ?covered(C); ?shortfall(N);
      .print("end of run: ", C, " of ", N, " kW delivered");
      finish;
      .stopMAS.

// Enforcement and reorganisation after a missed delivery.
+!repair(Ag, Kw)
   <- .print(Ag, " missed a delivery of ", Kw, " kW: suspended");
      suspend(Ag);
      ?backup(B);
      .send(B, achieve, take_over);
      wait_joined(B);
      !cover(Kw).

// Awards are for the suppliers; the coordinator ignores them.
+award(_, _, _, _).

{ include("$jacamo/templates/common-cartago.asl") }
{ include("$jacamo/templates/common-moise.asl") }
