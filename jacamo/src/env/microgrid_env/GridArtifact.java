package microgrid_env;

import java.io.FileWriter;
import java.io.IOException;
import java.io.PrintWriter;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import cartago.Artifact;
import cartago.GUARD;
import cartago.OPERATION;
import cartago.ObsProperty;
import cartago.OpFeedbackParam;
import jason.asSyntax.ASSyntax;
import jason.asSyntax.ListTerm;
import jason.asSyntax.ListTermImpl;

/**
 * The microgrid market and its logical clock (variant A of the study).
 *
 * The Contract Net runs through operations of this artifact rather than
 * plain messages, so the artifact sees every step: it checks who may open
 * a call for proposals, records each award as a commitment with a delivery
 * deadline, and checks the deadlines at each tick. The coordinator drives
 * the clock with tick(), so a run gives the same events in the same order
 * every time, and repair times are counted in ticks, as in the Python
 * variants.
 *
 * Every event is written to log/events-SCENARIO.csv: t, event, agent, kw.
 */
public class GridArtifact extends Artifact {

    /** A promise to deliver kw before a deadline (Singh-style commitment). */
    static final class Commitment {
        final String debtor;
        final int kw;
        final int deadline;
        boolean confirmed = false;
        boolean scheduled = false;
        String state = "active"; // active, fulfilled, violated

        Commitment(String debtor, int kw, int deadline) {
            this.debtor = debtor;
            this.kw = kw;
            this.deadline = deadline;
        }
    }

    static final class Proposal {
        final String agent;
        final int kw;
        final double price;

        Proposal(String agent, int kw, double price) {
            this.agent = agent;
            this.kw = kw;
            this.price = price;
        }
    }

    private String coordinator;
    private int expectedAtStart;
    private int deliveryDelay;
    private int round = 0;
    private int need = 0;
    private int initialNeed = -1;

    private final Set<String> market = new LinkedHashSet<>();
    private final Set<String> suspended = new LinkedHashSet<>();
    private final Set<String> answered = new LinkedHashSet<>();
    private final Map<String, Proposal> proposals = new LinkedHashMap<>();
    private final List<Commitment> commitments = new ArrayList<>();
    private final Map<String, Integer> violations = new LinkedHashMap<>();

    private PrintWriter log;

    /**
     * @param scenario       name used for the log file (nominal, failure)
     * @param coordinator    the only agent allowed to open a call for proposals
     * @param expected       participants that must join before the first round
     * @param deliveryDelay  ticks a supplier has to deliver after an award
     */
    void init(String scenario, String coordinator, int expected, int deliveryDelay) {
        this.coordinator = coordinator;
        this.expectedAtStart = expected;
        this.deliveryDelay = deliveryDelay;
        defineObsProperty("now", 0);
        defineObsProperty("need", 0);
        defineObsProperty("promised", 0);
        defineObsProperty("covered", 0);
        defineObsProperty("cfp", 0, 0);
        try {
            new java.io.File("log").mkdirs();
            log = new PrintWriter(new FileWriter("log/events-" + scenario + ".csv"), true);
            log.println("t,event,agent,kw");
        } catch (IOException e) {
            failed("cannot open the event log: " + e.getMessage());
        }
    }

    private String caller() {
        return getCurrentOpAgentId().getAgentName();
    }

    private int now() {
        return getObsProperty("now").intValue();
    }

    private void record(String event, String agent, int kw) {
        log.println(now() + "," + event + "," + agent + "," + kw);
    }

    private void violation(String agent, String kind, int kw) {
        violations.merge(agent, 1, Integer::sum);
        record("violation_" + kind, agent, kw);
    }

    private int sumKw(String state) {
        int total = 0;
        for (Commitment c : commitments) {
            if (c.state.equals(state)) total += c.kw;
        }
        return total;
    }

    private void refreshTotals() {
        getObsProperty("promised").updateValue(sumKw("active") + sumKw("fulfilled"));
        getObsProperty("covered").updateValue(sumKw("fulfilled"));
    }

    /* ---------- joining the market ---------- */

    @OPERATION
    void join_market() {
        market.add(caller());
        record("join", caller(), 0);
    }

    @GUARD
    boolean enough_participants() {
        return market.size() >= expectedAtStart;
    }

    /** Blocks the coordinator until the initial participants have joined. */
    @OPERATION
    void wait_participants() {
        await("enough_participants");
    }

    @GUARD
    boolean has_joined(String agent) {
        return market.contains(agent);
    }

    @OPERATION
    void wait_joined(String agent) {
        await("has_joined", agent);
    }

    /* ---------- Contract Net ---------- */

    /** Regimentation: only the coordinator may call for proposals. */
    @OPERATION
    void open_cfp(int needKw) {
        if (!caller().equals(coordinator)) {
            violation(caller(), "protocol", needKw);
            failed("only the coordinator may open a call for proposals");
            return;
        }
        round++;
        need = needKw;
        if (initialNeed < 0) initialNeed = needKw;
        proposals.clear();
        answered.clear();
        getObsProperty("need").updateValue(needKw);
        getObsProperty("cfp").updateValues(round, needKw);
        record("cfp", caller(), needKw);
    }

    @OPERATION
    void propose(int r, int kw, double price) {
        if (r != round || suspended.contains(caller()) || !market.contains(caller())) {
            violation(caller(), "protocol", kw);
            failed("proposal outside the current round, or from an agent not in the market");
            return;
        }
        proposals.put(caller(), new Proposal(caller(), kw, price));
        answered.add(caller());
        record("propose", caller(), kw);
    }

    @OPERATION
    void refuse(int r) {
        if (r == round) {
            answered.add(caller());
            record("refuse", caller(), 0);
        }
    }

    private int activeParticipants() {
        int n = 0;
        for (String a : market) {
            if (!suspended.contains(a)) n++;
        }
        return n;
    }

    @GUARD
    boolean all_answered() {
        return answered.size() >= activeParticipants();
    }

    /**
     * Waits for every active participant to answer, then awards the
     * cheapest proposals until the need is covered. Each award becomes a
     * commitment due deliveryDelay ticks from now.
     */
    @OPERATION
    void close_round(OpFeedbackParam<Integer> awardedKw) {
        await("all_answered");
        List<Proposal> sorted = new ArrayList<>(proposals.values());
        sorted.sort(Comparator.comparingDouble((Proposal p) -> p.price)
                .thenComparing(p -> p.agent));
        int remaining = need;
        int total = 0;
        for (Proposal p : sorted) {
            if (remaining <= 0) break;
            int kw = Math.min(p.kw, remaining);
            Commitment c = new Commitment(p.agent, kw, now() + deliveryDelay);
            commitments.add(c);
            remaining -= kw;
            total += kw;
            defineObsProperty("award", round, ASSyntax.createAtom(p.agent), kw, c.deadline);
            record("award", p.agent, kw);
        }
        refreshTotals();
        awardedKw.set(total);
    }

    /** The awarded supplier accepts the commitment. */
    @OPERATION
    void confirm(int r) {
        for (Commitment c : commitments) {
            if (c.debtor.equals(caller()) && c.state.equals("active") && !c.confirmed) {
                c.confirmed = true;
                record("confirm", caller(), c.kw);
            }
        }
    }

    @GUARD
    boolean all_confirmed() {
        for (Commitment c : commitments) {
            if (c.state.equals("active") && !c.confirmed) return false;
        }
        return true;
    }

    @OPERATION
    void wait_confirmations() {
        await("all_confirmed");
    }

    /** A supplier schedules its delivery; it lands at the next tick. */
    @OPERATION
    void schedule() {
        for (Commitment c : commitments) {
            if (c.debtor.equals(caller()) && c.state.equals("active")) {
                c.scheduled = true;
                record("schedule", caller(), c.kw);
            }
        }
    }

    /* ---------- clock and enforcement ---------- */

    /**
     * Advances the clock by one tick. Scheduled deliveries are fulfilled;
     * active commitments past their deadline are violated. Returns the
     * violated ones as [m(Agent, Kw), ...] so the coordinator can repair
     * in the same step.
     */
    @OPERATION
    void tick(OpFeedbackParam<ListTerm> missed) {
        ObsProperty clock = getObsProperty("now");
        clock.updateValue(clock.intValue() + 1);
        ListTerm out = new ListTermImpl();
        ListTerm tail = out;
        for (Commitment c : commitments) {
            if (!c.state.equals("active")) continue;
            if (c.scheduled) {
                c.state = "fulfilled";
                record("deliver", c.debtor, c.kw);
            } else if (now() > c.deadline) {
                c.state = "violated";
                violation(c.debtor, "commitment", c.kw);
                tail = tail.append(ASSyntax.createStructure("m",
                        ASSyntax.createAtom(c.debtor), ASSyntax.createNumber(c.kw)));
            }
        }
        refreshTotals();
        missed.set(out);
    }

    /** Enforcement: a suspended agent leaves the market. */
    @OPERATION
    void suspend(String agent) {
        if (!caller().equals(coordinator)) {
            failed("only the coordinator may suspend an agent");
            return;
        }
        suspended.add(agent);
        defineObsProperty("suspended_agent", ASSyntax.createAtom(agent));
        record("suspend", agent, violations.getOrDefault(agent, 0));
    }

    @OPERATION
    void finish() {
        record("end_covered", "grid", sumKw("fulfilled"));
        record("end_need", "grid", Math.max(initialNeed, 0));
        log.flush();
    }
}
