// SPDX-License-Identifier: GPL-3.0-only
package catanbot.jsettlers;

import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import soc.game.ResourceSet;
import soc.game.SOCGame;
import soc.game.SOCGameOptionSet;
import soc.game.SOCResourceSet;
import soc.game.SOCTradeOffer;
import soc.message.SOCMessage;
import soc.message.SOCMessageForGame;
import soc.robot.SOCRobotClient;

/** The opt-in fork seam. Stock Practice never loads the fork's types. */
public final class TabletopPractice {
    private TabletopPractice() {}

    private static final class Fork {
        static final Class<?> MESSAGE = type("soc.message.SOCTabletopTrade");
        static final Class<?> REPLY = type("soc.message.SOCTabletopTrade$Reply");
        static final Method ACTIVE = method(SOCGame.class, "isTabletopPractice");
        static final Method CLASSIC_OPTIONS = method(SOCGameOptionSet.class, "applyTabletopPracticeOptions");
        static final Method BANK = method(SOCGame.class, "getTabletopBankAmount", int.class);
        static final Method BANK_SNAPSHOT = method(SOCGame.class, "getTabletopBankSnapshot");
        static final Method DISCOVERY = method(SOCGame.class, "isTabletopDiscoveryPick", ResourceSet.class);
        static final Method PICK_COUNT = method(SOCGame.class, "getTabletopDiscoveryPickCount");
        static final Method SNAPSHOT = method(type("soc.server.TabletopTradeMarket"), "snapshot", SOCGame.class);
        static final Method LAST_UPDATE = method(type("soc.server.TabletopTradeMarket"), "lastUpdate", SOCGame.class);
        static final Method GENERATION = method(MESSAGE, "getGeneration");
        static final Method OWNER = method(MESSAGE, "getOwner");
        static final Method AUDIENCE = method(MESSAGE, "getAudienceMask");
        static final Method GIVE = method(MESSAGE, "getGive");
        static final Method GET = method(MESSAGE, "getGet");
        static final Method REPLIES = method(MESSAGE, "getReplies");
        static final Method OUTCOME = method(MESSAGE, "getOutcome");
        static final Method CHOICE = method(MESSAGE, "getChoiceId");
        static final Method SELLER = method(REPLY, "getSeat");
        static final Method KIND = method(REPLY, "getKind");
        static final Method ID = method(REPLY, "getId");
        static final Method REPLY_GIVE = method(REPLY, "getGive");
        static final Method REPLY_GET = method(REPLY, "getGet");
        static final Method ACCEPT = method(MESSAGE, "accept", String.class, long.class);
        static final Method DECLINE = method(MESSAGE, "decline", String.class, long.class);
        static final Method COUNTER = method(MESSAGE, "counter", String.class, long.class,
                SOCResourceSet.class, SOCResourceSet.class);
        static final Method CHOOSE = method(MESSAGE, "choose", String.class, long.class, long.class);
        static final Method CANCEL = method(MESSAGE, "cancel", String.class, long.class);
    }

    private static Class<?> type(String name) {
        try {
            return Class.forName(name);
        } catch (ClassNotFoundException e) {
            throw new IllegalStateException("Tabletop Practice requires its matching JSettlers fork", e);
        }
    }

    private static Method method(Class<?> type, String name, Class<?>... args) {
        try {
            return type.getMethod(name, args);
        } catch (NoSuchMethodException e) {
            throw new IllegalStateException("Tabletop Practice fork is missing " + type.getName() + "." + name, e);
        }
    }

    private static Object call(Method method, Object target, Object... args) {
        try {
            return method.invoke(target, args);
        } catch (IllegalAccessException e) {
            throw new IllegalStateException("Cannot call Tabletop Practice " + method.getName(), e);
        } catch (InvocationTargetException e) {
            Throwable cause = e.getCause();
            if (cause instanceof RuntimeException)
                throw (RuntimeException) cause;
            if (cause instanceof Error)
                throw (Error) cause;
            throw new IllegalStateException("Tabletop Practice " + method.getName() + " failed", cause);
        }
    }

    public static boolean enabled(SOCGame game) {
        return Boolean.getBoolean("jsettlers.tabletopPractice") && (Boolean) call(Fork.ACTIVE, game);
    }

    public static SOCGameOptionSet classicOptions(SOCGameOptionSet input) {
        if (!Boolean.getBoolean("jsettlers.tabletopPractice"))
            return input;
        SOCGameOptionSet fixed = input == null ? new SOCGameOptionSet() : new SOCGameOptionSet(input, true);
        call(Fork.CLASSIC_OPTIONS, fixed);
        return fixed;
    }

    public static int bank(SOCGame game, int resource) {
        return enabled(game) ? (Integer) call(Fork.BANK, game, resource) : -1;
    }

    public static int[] bankSnapshot(SOCGame game) {
        return enabled(game) ? (int[]) call(Fork.BANK_SNAPSHOT, game) : null;
    }

    public static boolean discovery(SOCGame game, ResourceSet cards) {
        return !enabled(game) || (Boolean) call(Fork.DISCOVERY, game, cards);
    }

    public static int discoveryPicks(SOCGame game) {
        return enabled(game) ? (Integer) call(Fork.PICK_COUNT, game) : 2;
    }

    public static boolean isMessage(SOCMessageForGame message) {
        return Boolean.getBoolean("jsettlers.tabletopPractice") && Fork.MESSAGE.isInstance(message);
    }

    public static final class Reply {
        public final int seat;
        public final String kind;
        public final long id;
        public final SOCResourceSet give, get;  // Original buyer's direction.

        private Reply(Object raw) {
            seat = (Integer) call(Fork.SELLER, raw);
            kind = (String) call(Fork.KIND, raw);
            id = (Long) call(Fork.ID, raw);
            give = resources(Fork.REPLY_GIVE, raw);
            get = resources(Fork.REPLY_GET, raw);
        }

        public boolean payable() {
            return "willing".equals(kind) || "counter".equals(kind);
        }
    }

    public static final class Offer {
        public final long generation;
        public final int owner, audience;
        public final String outcome;
        public final long choice;
        public final SOCResourceSet give, get;  // Original buyer's direction.
        public final List<Reply> replies;

        private Offer(Object raw) {
            generation = (Long) call(Fork.GENERATION, raw);
            owner = (Integer) call(Fork.OWNER, raw);
            audience = (Integer) call(Fork.AUDIENCE, raw);
            outcome = (String) call(Fork.OUTCOME, raw);
            choice = (Long) call(Fork.CHOICE, raw);
            give = resources(Fork.GIVE, raw);
            get = resources(Fork.GET, raw);
            List<Reply> copied = new ArrayList<>();
            for (Object reply : (List<?>) call(Fork.REPLIES, raw))
                copied.add(new Reply(reply));
            replies = Collections.unmodifiableList(copied);
        }

        public Reply reply(int seat) {
            for (Reply reply : replies)
                if (reply.seat == seat)
                    return reply;
            return null;
        }

        public Reply choice() {
            for (Reply reply : replies)
                if (reply.id == choice && reply.payable())
                    return reply;
            return null;
        }

        boolean matches(SOCTradeOffer offer) {
            if (owner != offer.getFrom() || !give.equals(offer.getGiveSet()) || !get.equals(offer.getGetSet()))
                return false;
            boolean[] recipients = offer.getTo();
            for (int seat = 0; seat < recipients.length; seat++)
                if (recipients[seat] != ((audience & (1 << seat)) != 0))
                    return false;
            return true;
        }

        public int nextSeller(int players) {
            for (int offset = 1; offset < players; offset++) {
                int seat = (owner + offset) % players;
                Reply reply = reply(seat);
                if ((audience & (1 << seat)) != 0
                        && (reply == null || "pending".equals(reply.kind)))
                    return seat;
            }
            return -1;
        }

        public SOCTradeOffer standardOffer(SOCGame game) {
            boolean[] to = new boolean[game.maxPlayers];
            for (int seat = 0; seat < to.length; seat++)
                to[seat] = (audience & (1 << seat)) != 0;
            return new SOCTradeOffer(game.getName(), owner, to, give, get);
        }
    }

    private static SOCResourceSet resources(Method method, Object target) {
        SOCResourceSet value = (SOCResourceSet) call(method, target);
        return value == null ? null : new SOCResourceSet(value);
    }

    /** Server snapshot. The caller keeps the regular game monitor if it also reads player wallets. */
    public static Offer snapshot(SOCGame game) {
        return enabled(game) ? offer(call(Fork.SNAPSHOT, null, game)) : null;
    }

    /** Last server update also carries the final typed reply ledger for a closed invitation. */
    public static Offer lastUpdate(SOCGame game) {
        return enabled(game) ? offer(call(Fork.LAST_UPDATE, null, game)) : null;
    }

    /** Public snapshot delivered to a local robot client by the server. */
    public static Offer offer(Object message) {
        if (message == null || (Long) call(Fork.GENERATION, message) <= 0)
            return null;
        return new Offer(message);
    }

    public static void respond(SOCRobotClient client, SOCGame game, Offer offer, boolean accept) {
        send(client, accept ? Fork.ACCEPT : Fork.DECLINE, game.getName(), offer.generation);
    }

    public static void counter(SOCRobotClient client, SOCGame game, Offer offer,
                               SOCResourceSet sellerGives, SOCResourceSet sellerGets) {
        send(client, Fork.COUNTER, game.getName(), offer.generation, sellerGives, sellerGets);
    }

    public static void choose(SOCRobotClient client, SOCGame game, Offer offer, Reply reply) {
        send(client, Fork.CHOOSE, game.getName(), offer.generation, reply.id);
    }

    public static void cancel(SOCRobotClient client, SOCGame game, Offer offer) {
        send(client, Fork.CANCEL, game.getName(), offer.generation);
    }

    private static void send(SOCRobotClient client, Method factory, Object... parameters) {
        client.put(((SOCMessage) call(factory, null, parameters)).toCmd());
    }
}
