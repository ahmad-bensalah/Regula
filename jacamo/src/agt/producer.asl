// Supplier of the microgrid (roles: producer or storage, mission m_supply).
//
// Beliefs set in the .jcm file:
//   capacity(Kw)     power it can offer
//   price(P)         price per kWh
//   reliable(B)      false: it promises and never delivers (failure scenario)
//   standby          no role at the start; joins only when asked (pv_backup)

!start.

+!start : standby.
+!start <- join_market.

sold(0).   // kW already promised in earlier rounds

// Answer each call for proposals with the capacity it has left.
+cfp(R, Need)
   : R > 0 & not standby & .my_name(Me) & not suspended_agent(Me)
     & capacity(C) & sold(S) & C - S > 0 & price(P)
   <- .min([C - S, Need], Kw);
      propose(R, Kw, P).
+cfp(R, _)
   : R > 0 & not standby & .my_name(Me) & not suspended_agent(Me)
   <- refuse(R).
+cfp(_, _).

// An award is a commitment: confirm it, then deliver if reliable.
+award(R, Me, Kw, Deadline)
   : .my_name(Me) & reliable(true)
   <- !sell(Kw);
      confirm(R);
      .print("committed to ", Kw, " kW before tick ", Deadline);
      schedule.
+award(R, Me, Kw, Deadline)
   : .my_name(Me)
   <- !sell(Kw);
      confirm(R);
      .print("committed to ", Kw, " kW before tick ", Deadline, ", will not deliver").
+award(_, _, _, _).

+!sell(Kw) <- ?sold(S); -+sold(S + Kw).

// Reorganisation: the coordinator asks the standby agent to take a
// producer role in the Moise group and to join the market.
+!take_over
   <- -standby;
      ?joined(mg_org, OrgWks);
      lookupArtifact(mg, GrArt)[wid(OrgWks)];
      adoptRole(producer)[artifact_id(GrArt)];
      .print("adopted the producer role");
      join_market.

+?joined(Name, Id) <- .wait(100); ?joined(Name, Id).

{ include("$jacamo/templates/common-cartago.asl") }
{ include("$jacamo/templates/common-moise.asl") }
