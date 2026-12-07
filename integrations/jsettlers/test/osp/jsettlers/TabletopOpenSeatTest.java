// SPDX-License-Identifier: GPL-3.0-only
package osp.jsettlers;

import java.lang.management.ManagementFactory;
import java.lang.management.ThreadInfo;
import java.util.List;
import java.util.Map;
import java.util.Properties;
import java.util.concurrent.TimeUnit;

import colonist.jsettlers.TabletopPractice;
import soc.baseclient.ServerConnectInfo;
import soc.game.SOCGame;
import soc.game.SOCGameOptionSet;
import soc.game.SOCResourceConstants;
import soc.game.SOCResourceSet;
import soc.game.SOCTradeOffer;
import soc.message.SOCAcceptOffer;
import soc.message.SOCMakeOffer;
import soc.message.SOCMessage;
import soc.message.SOCMessageForGame;
import soc.message.SOCRejectOffer;
import soc.message.SOCTabletopTrade;
import soc.server.GameMessageHandler;
import soc.server.SOCGameHandler;
import soc.server.SOCServer;
import soc.server.genericServer.StringConnection;
import soc.util.CappedQueue;
import soc.util.SOCRobotParameters;

/** Real serial JSettlers request dispatch and its Open Seat recording, with no robot workers. */
public final class TabletopOpenSeatTest
{
    private static final int ORE = SOCResourceConstants.ORE, WHEAT = SOCResourceConstants.WHEAT;
    private static final int WOOD = SOCResourceConstants.WOOD;

    private static void check(boolean ok, String note)
    {
        if (! ok)
            throw new AssertionError(note);
    }

    private static SOCResourceSet cards(int resource, int count)
    {
        SOCResourceSet cards = new SOCResourceSet();
        cards.add(count, resource);
        return cards;
    }

    private static class Fixture
    {
        final SOCGame game;
        final SOCServer server;
        final String room = "Open-Seat-Tabletop";
        final MoveLog log;
        final OSPGame osp;
        final GameMessageHandler handler;
        final StringConnection[] clients = new StringConnection[4];
        final int owner, first, second, third;

        Fixture()
        {
            Properties props = new Properties();
            props.setProperty(SOCServer.PROP_JSETTLERS_STARTROBOTS, "0");
            server = OSPServer.practice(props);
            game = server.createGameAndBroadcast(null, room, null, false);
            game.isPractice = true;
            for (int pn = 0; pn < 4; pn++)
            {
                game.addPlayer("Player" + pn, pn);
                clients[pn] = new StringConnection();
                clients[pn].setData("Player" + pn);
                clients[pn].setVersion(2600);
            }
            SOCGameHandler gameHandler = new SOCGameHandler(server);
            gameHandler.startGame(game);
            game.setGameState(SOCGame.PLAY1);
            owner = (game.getFirstPlayer() + 2) % 4;
            first = (owner + 1) % 4;
            second = (owner + 2) % 4;
            third = (owner + 3) % 4;
            game.setCurrentPlayerNumber(owner);
            game.getPlayer(owner).getResources().add(cards(ORE, 6));
            game.getPlayer(first).getResources().add(cards(WHEAT, 3));
            game.getPlayer(third).getResources().add(cards(WOOD, 2));
            log = OSPServer.logOf(game);
            osp = log.osp;
            handler = gameHandler.getMessageHandler();
        }

        void send(int pn, SOCMessageForGame message) throws Exception
        {
            SOCMessage decoded = SOCMessage.toMsg(((SOCMessage) message).toCmd());
            check(decoded instanceof SOCMessageForGame, "could not round-trip tabletop wire");
            check(MoveLog.dispatchAs(log, handler, game, (SOCMessageForGame) decoded, clients[pn], osp.seatOf(pn)),
                "real server rejected an unsupported message type " + ((SOCMessage) message).getType());
        }

        TabletopPractice.Offer post(boolean all) throws Exception
        {
            boolean[] to = new boolean[4];
            to[first] = true;
            to[second] = to[third] = all;
            send(owner, new SOCMakeOffer(room, new SOCTradeOffer(room, owner, to, cards(ORE, 1), cards(WHEAT, 1))));
            TabletopPractice.Offer open = TabletopPractice.snapshot(game);
            check(open != null && open.owner == owner && open.nextSeller(4) == first, "opening snapshot differs");
            return open;
        }

        int amount(int pn, int type)
        {
            return game.getPlayer(pn).getResources().getAmount(type);
        }
    }

    private static void closingGameCannotBeRead(Fixture f) throws Exception
    {
        OSPRobotClient client = new OSPRobotClient(new ServerConnectInfo("offline", ""), "spectator", "");
        OSPRobotBrain brain = new OSPRobotBrain(client, new SOCRobotParameters(0, 0, 0, 0, 0, 0, 0, 0, 1),
            f.game, new CappedQueue<>());
        OSPServer.BRAINS.add(brain);
        Thread destroy = new Thread(() -> f.server.destroyGameAndBroadcast(f.room, "test close"));
        destroy.setDaemon(true);
        try
        {
            synchronized (brain)
            {
                destroy.start();
                long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(3);
                boolean reachedWorker = false;
                while (System.nanoTime() < deadline)
                {
                    ThreadInfo thread = ManagementFactory.getThreadMXBean().getThreadInfo(destroy.getId());
                    if (thread != null && thread.getLockInfo() != null
                        && thread.getLockInfo().getIdentityHashCode() == System.identityHashCode(brain))
                    {
                        reachedWorker = true;
                        break;
                    }
                    Thread.sleep(5);
                }
                check(reachedWorker, "did not pause real deletion while it was finishing the worker");
                check(OSPServer.read(f.game, f.log, () -> new OSPGame(f.game).state(-1)) == null
                    && OSPServer.logOf(f.game) == null, "a new robot look reopened the retiring game");
            }
            destroy.join(3000);
            check(!destroy.isAlive() && f.server.getGame(f.room) == null && OSPServer.logOf(f.game) == null,
                "real game deletion did not complete or its stale reference reopened the recorder");
        }
        finally
        {
            OSPServer.BRAINS.remove(brain);
        }
    }

    public static void main(String[] args)
    {
        try
        {
            check(Boolean.getBoolean("jsettlers.tabletopPractice"), "pass the opt-in JVM property");
            SOCGameOptionSet requested = SOCGameOptionSet.getAllKnownOptions();
            requested.get("NT").setBoolValue(true);
            requested.get("PL").setIntValue(6);
            SOCGameOptionSet fixed = TabletopPractice.classicOptions(requested);
            check(requested.get("NT").getBoolValue() && requested.get("PL").getIntValue() == 6
                && fixed.get("PL").getIntValue() == 4 && fixed.get("NT") == null && fixed.get("SC") == null
                && fixed.get("PLB") == null && fixed.get("SBL") == null && fixed.get("VP") != null,
                "tabletop lobby did not fix classic four seats and trading only");
            Fixture f = new Fixture();
            Map<String, Object> rules = OSPRobotBrain.ruleset(f.game);
            check("rulebook".equals(rules.get("player_trading")) && "rulebook".equals(rules.get("bank_shortage"))
                && rules.containsKey("offer_limit") && rules.get("offer_limit") == null, "native ruleset differs");
            check(TabletopPractice.bank(f.game, ORE) == 13, "authoritative finite bank omitted");

            TabletopPractice.Offer open = f.post(true);
            f.game.getPlayer(f.owner).setRobotFlag(true, false);
            StringConnection robot = new StringConnection(f.clients[f.owner]);
            robot.setAccepted();
            SOCTradeOffer duplicate = open.standardOffer(f.game);
            f.send(f.owner, new SOCMakeOffer(f.room, duplicate));
            robot.readNext();  // Human-readable reason precedes robot's structured rejection.
            SOCMessage rejection = SOCMessage.toMsg(robot.readNext());
            check(rejection instanceof SOCRejectOffer
                && ((SOCRejectOffer) rejection).getPlayerNumber() == f.owner
                && ((SOCRejectOffer) rejection).getReasonCode() == SOCRejectOffer.REASON_CANNOT_MAKE_OFFER
                && TabletopPractice.snapshot(f.game).generation == open.generation && f.log.size() == 1,
                "duplicate submission must reject exactly once without replacing the live invitation");
            f.send(f.third, SOCTabletopTrade.counter(f.room, open.generation, cards(WOOD, 1), cards(ORE, 2)));
            f.send(f.second, SOCTabletopTrade.decline(f.room, open.generation));
            check(f.log.size() == 1 && f.osp.acting() == f.osp.seatOf(f.first), "early responses became public");
            f.send(f.first, SOCTabletopTrade.accept(f.room, open.generation));
            check(f.log.size() == 4 && f.amount(f.owner, ORE) == 6 && f.amount(f.first, WHEAT) == 3,
                "off-turn willingness paid or lost the clockwise prefix");
            TabletopPractice.Offer ready = TabletopPractice.snapshot(f.game);
            long counter = ready.reply(f.third).id;
            check(f.osp.pickMoves(f.osp.seatOf(f.owner)).size() == 3, "buyer lost a payable original or counter");
            f.send(f.owner, SOCTabletopTrade.choose(f.room, open.generation + 1000, counter));
            check(f.log.size() == 4 && f.amount(f.owner, ORE) == 6, "stale generation paid");
            f.send(f.owner, SOCTabletopTrade.choose(f.room, open.generation, counter));
            check(f.log.size() == 5 && f.amount(f.owner, ORE) == 4 && f.amount(f.owner, WOOD) == 1
                && f.amount(f.third, ORE) == 2 && f.amount(f.third, WOOD) == 1 && f.amount(f.first, WHEAT) == 3,
                "selected counter failed typed payment");
            List<Map<String, Object>> steps = f.log.stepsFrom(0);
            check(steps.size() == 5
                && "respond".equals(((List<?>) steps.get(1).get("action")).get(0))
                && Json.integer(steps.get(1).get("seat")) == f.osp.seatOf(f.first)
                && Json.integer(steps.get(2).get("seat")) == f.osp.seatOf(f.second)
                && "counter".equals(((List<?>) steps.get(3).get("action")).get(0))
                && Json.integer(steps.get(3).get("seat")) == f.osp.seatOf(f.third)
                && "confirm".equals(((List<?>) steps.get(4).get("action")).get(0)), "invalid native follow records");

            open = f.post(false);
            f.send(f.first, new SOCAcceptOffer(f.room, f.first, f.owner));
            check(f.amount(f.owner, ORE) == 4 && f.amount(f.first, WHEAT) == 3, "stock accept paid directly");
            ready = TabletopPractice.snapshot(f.game);
            if (ready.nextSeller(4) != -1)
                f.send(f.first, SOCTabletopTrade.accept(f.room, open.generation));
            ready = TabletopPractice.snapshot(f.game);
            f.send(f.owner, SOCTabletopTrade.choose(f.room, open.generation, ready.reply(f.first).id));
            check(f.amount(f.owner, ORE) == 3 && f.amount(f.owner, WHEAT) == 1 && f.amount(f.first, ORE) == 1,
                "selected original failed typed payment");

            open = f.post(true);
            f.send(f.first, SOCTabletopTrade.accept(f.room, open.generation));
            ready = TabletopPractice.snapshot(f.game);
            long before = f.log.size();
            f.send(f.owner, SOCTabletopTrade.choose(f.room, open.generation, ready.reply(f.first).id));
            check(f.log.size() == before && f.amount(f.owner, ORE) == 3
                && f.osp.pickMoves(f.osp.seatOf(f.owner)).isEmpty(), "owner paid before every seller replied");
            f.send(f.third, SOCTabletopTrade.counter(f.room, open.generation, cards(WOOD, 1), cards(ORE, 2)));
            f.send(f.owner, SOCTabletopTrade.cancel(f.room, open.generation));
            check(f.log.size() == before + 3 && TabletopPractice.snapshot(f.game) == null
                && f.amount(f.owner, ORE) == 3 && f.log.gaps() == 0,
                "unfinished cancel must replay its declined/countered prefix then cancel");
            open = f.post(false);
            before = f.log.size();
            f.send(f.first, SOCTabletopTrade.decline(f.room, open.generation));
            check(f.log.size() == before + 1 && TabletopPractice.snapshot(f.game) == null
                && "main".equals(f.osp.prompt()) && f.log.gaps() == 0,
                "all declines should advance to main without an extra cancel");
            check(TabletopPractice.bank(f.game, ORE) == 13, "domestic transfers changed finite bank");
            closingGameCannotBeRead(f);
            System.exit(0);
        }
        catch (Throwable problem)
        {
            problem.printStackTrace();
            System.exit(1);
        }
    }
}
