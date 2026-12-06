using System.Text.Json;
using System.Text.Json.Nodes;
using Agents;
using Agents.Inference;
using Common;
using Common.Actions;
using Common.OSP;
using GameAction = Common.Actions.Action;

// The caller supplies a redacted position and the exact legal ordinary menu.
// Only inference and action encoding are used from the installed engine.
var net = new StateValueNet(args.Single(), intraOpThreads: 1, provider: InferenceProvider.CPU);
var vectorizer = StateVectorizer.For(net);
var policy = net.Policy ?? throw new InvalidDataException("Missing pretrained policy head");
OSPCodec? codec = null;
string? line;
while ((line = Console.ReadLine()) != null)
{
    var request = JsonNode.Parse(line)!.AsObject();
    if (request["board"] is JsonNode board)
        codec = new OSPCodec(OSPCodec.BuildBoard(board));
    var current = codec ?? throw new InvalidDataException("Board required on first request");
    var state = request["state"]!;
    var legal = request["legal"]!.AsArray();
    var game = current.BuildState(state, legal);
    // BuildState has no last-roll argument. Replace its random placeholder with
    // the last visible total. Opening observations can legitimately lack a roll.
    int total = state["last_visible_roll"]!.GetValue<int>();
    int firstDie = Math.Min(6, total / 2);
    game.Turn.LastRoll = total == 0 ? default : new RollResult {
        First = (byte)firstDie, Second = (byte)(total - firstDie)
    };
    if (game.Turn.TypeOfRound == TurnState.RoundType.Normal)
        game.Turn.MustRoll = !state["has_rolled"]!.GetValue<bool>();
    game.Turn.HasPlayedDevelopmentCard = state["has_played_dev"]!.GetValue<bool>();
    var inputs = vectorizer.Vectorize(game);
    var seat = checked((sbyte)state["current"]!.GetValue<int>());
    var actions = legal.Select(move => Translate(current, seat, game.Turn.TypeOfRound, move!.AsArray())).ToArray();
    var result = net.Evaluate(inputs, withPlacements: false, withPolicy: true);
    var scores = new float[actions.Length];
    ActionEncoding.Logits(result.PolicyQueries!, policy.Embeddings, policy.Dim, actions, scores);
    var query = Convert.ToBase64String(System.Runtime.InteropServices.MemoryMarshal.AsBytes(result.PolicyQueries!.AsSpan()));
    Console.WriteLine(JsonSerializer.Serialize(new { scores, query, wins = result.WinProbabilities }));
}

static ResourceCardType Card(JsonNode? node) =>
    Enum.Parse<ResourceCardType>(node!.GetValue<string>(), ignoreCase: true);

static GameAction Translate(OSPCodec codec, sbyte seat, TurnState.RoundType round, JsonArray move)
{
    bool first = round == TurnState.RoundType.FirstInitial;
    bool second = round == TurnState.RoundType.SecondInitial;
    switch (move[0]!.GetValue<string>())
    {
        case "build_settlement":
            var vertex = codec.IntersectionIndex(move[1]!);
            if (first) return new FirstInitialSettlementAction(seat, vertex);
            if (second) return new SecondInitialSettlementAction(seat, vertex);
            return new SettlementAction(seat, vertex);
        case "build_road":
            var edge = codec.EdgeIndex(move[1]!);
            if (first) return new FirstInitialRoadAction(seat, edge);
            if (second) return new SecondInitialRoadAction(seat, edge);
            return new RoadAction(seat, edge);
        case "build_city": return new CityAction(seat, codec.IntersectionIndex(move[1]!));
        case "roll": return new RollAction(seat);
        case "end_turn": return new EndTurnAction(seat);
        case "buy_development": return new BuyDevelopmentCardAction(seat);
        case "play_knight": return new KnightAction(seat);
        case "play_road_building": return new RoadBuildingAction(seat);
        case "play_monopoly": return new MonopolyAction(seat, Card(move[1]));
        case "play_year_of_plenty":
            var choices = move[1]!.AsArray();
            return new YearOfPlentyAction(seat, Card(choices[0]), choices.Count == 2 ? Card(choices[1]) : null);
        case "move_robber":
            var destination = move[1]!;
            sbyte? victim = destination["victim"] is JsonNode v ? checked((sbyte)v.GetValue<int>()) : null;
            return new RobberAction(seat, codec.TileIndex(destination["hex"]!), victim);
        case "bank_trade":
            var terms = move[1]!;
            var payment = terms["give"]!.AsObject().Single();
            var give = Enum.Parse<ResourceCardType>(payment.Key, true);
            var get = Enum.Parse<ResourceCardType>(terms["get"]!.AsObject().Single().Key, true);
            return payment.Value!.GetValue<int>() switch
            {
                2 => new TwoToOneTradeAction(seat, give, get),
                3 => new ThreeToOneTradeAction(seat, give, get),
                4 => new FourToOneTradeAction(seat, give, get),
                _ => throw new InvalidDataException("Unexpected bank price")
            };
        default: throw new InvalidDataException("Unmapped ordinary action");
    }
}
