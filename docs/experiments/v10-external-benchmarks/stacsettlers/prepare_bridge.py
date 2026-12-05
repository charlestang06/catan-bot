"""Patch an isolated copy of the pinned upstream Open Seat StacSettlers bridge."""

import sys
from pathlib import Path


def change(path, substitutions):
    source = path.read_text()
    for before, after in substitutions:
        if source.count(before) != 1:
            raise ValueError(f"Unexpected upstream source in {path}: {before!r}")
        source = source.replace(before, after)
    path.write_text(source)


def main():
    root = Path(sys.argv[1]) / "src/osp/stacsettlers"
    change(root / "GameRecord.java", [
        ("final int seed = new java.util.Random().nextInt(Integer.MAX_VALUE);",
         'final int seed = Integer.getInteger("bench.seed", new java.util.Random().nextInt(Integer.MAX_VALUE));'),
    ])
    change(root / "OSPServer.java", [
        ("    @Override\n    public void processCommand", """
    @Override
    protected void startGame(SOCGame game)
    {
        Long seed = Long.getLong("bench.seed");
        if (seed != null) {
            seed(game, SOCGame.class, seed ^ 0x61c8864680b583ebL);
            seed(game.getBoard(), soc.game.SOCBoard.class, seed);
        }
        super.startGame(game);
    }

    private static void seed(Object object, Class<?> type, long seed)
    {
        try {
            java.lang.reflect.Field field = type.getDeclaredField("rand");
            field.setAccessible(true);
            ((java.util.Random) field.get(object)).setSeed(seed);
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException(e);
        }
    }

    @Override
    public void processCommand"""),
        ("            log.dispatch(message, seat, () -> super.processCommand(command, connection));", """
            int limit = Integer.getInteger("bench.max_steps", Integer.MAX_VALUE);
            if (log.size() >= limit && !log.osp.isOver()) {
                System.err.println("bench-cap steps " + log.size());
                System.exit(4);
            }
            if (seat >= 0 && message instanceof soc.message.SOCGameTextMsg) {
                String text = ((soc.message.SOCGameTextMsg) message).getText();
                if (text != null && text.startsWith(soc.dialogue.StacTradeMessage.TRADE)) {
                    soc.dialogue.StacTradeMessage trade = null;
                    try {
                        trade = soc.dialogue.StacTradeMessage.parse(soc.dialogue.StacDialogueManager.fromMessage(text));
                    } catch (RuntimeException ignored) { }
                    if (trade != null && trade.getOffer() != null) {
                        String kind = log.osp.seatOf(log.game.getCurrentPlayerNumber()) == seat ? "offer" : "counter";
                        System.err.println("bench-trade " + seat + " " + kind);
                    }
                }
            }
            log.dispatch(message, seat, () -> super.processCommand(command, connection));"""),
    ])
    change(root / "OSPGame.java", [
        ("        Map<String, Object> view = copy(state);",
         """        Map<String, Object> view = copy(state);
        // There is no resource bank. The nominal totals would reveal private discards.
        Map<String, Object> bank = (Map<String, Object>) view.get("bank");
        bank.keySet().retainAll(java.util.Collections.singleton("development"));"""),
    ])
    change(root / "OSPRobotBrain.java", [
        ("    private boolean pinged;",
         "    private boolean pinged;\n    private Map<String, Object> benchmarkReplies;"),
        ('        for (Object s : own.to)\n            own.answers.putIfAbsent',
         '        benchmarkReplies = new LinkedHashMap<>(own.answers);\n'
         '        for (Object s : own.to)\n            own.answers.putIfAbsent'),
        ("            decide.put(\"legal\", legal);",
         """            decide.put("legal", legal);
            if (benchmarkReplies != null) {
                decide.put("benchmark_trade_replies", benchmarkReplies);
                benchmarkReplies = null;
            }"""),
        ('                if (action.get(0).equals("move_robber") && result != null && mover != seat\n'
         '                    && Json.integer(((Map<String, Object>) action.get(1)).get("victim")) != seat)\n'
         '                    result.put("stolen", "unknown");',
         """                if (action.get(0).equals("move_robber") && result != null && mover != seat
                    && (!( ((Map<String, Object>) action.get(1)).get("victim") instanceof Number)
                        || Json.integer(((Map<String, Object>) action.get(1)).get("victim")) != seat))
                    result.put("stolen", "unknown");
                if (action.get(0).equals("discard") && mover != seat) {
                    long amount = ((Map<String, Object>) action.get(1)).values().stream()
                        .mapToLong(Json::integer).sum();
                    message.put("action", Json.array("discard", Json.object("unknown", amount)));
                }"""),
    ])


if __name__ == "__main__":
    main()
