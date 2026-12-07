// First-party transport for the separately installed Compact256 release.
// Bind to the verified assembly without rebuilding or redistributing it.
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.Loader;
using System.Text.Json.Nodes;
using System.Threading;
using System.Threading.Tasks;

internal static class WarmSeats
{
    private sealed class Route : IDisposable
    {
        private readonly BlockingCollection<(string Wire, TaskCompletionSource<JsonObject> Reply)> queue = new();
        private readonly Thread thread;
        private string game;
        private int seatNumber;
        private bool ended;

        internal Route(Func<TextWriter, object> factory, MethodInfo run)
        {
            thread = new Thread(() =>
            {
                using var log = new StringWriter();
                object seat = null;
                foreach (var (wire, reply) in queue.GetConsumingEnumerable())
                {
                    try
                    {
                        seat ??= factory(log);
                        using var input = new StringReader(wire + "\n");
                        using var output = new StringWriter();
                        run.Invoke(seat, new object[] { input, output });
                        string answer = output.ToString();
                        reply.SetResult(new JsonObject
                        {
                            ["answer"] = answer.Length == 0 ? null : JsonNode.Parse(answer),
                            ["stderr"] = log.ToString(),
                        });
                        log.GetStringBuilder().Clear();
                    }
                    catch (Exception error)
                    {
                        reply.SetException(error);
                    }
                }
            }) { IsBackground = true };
            // The stock before handler seeds thread-local random streams.
            thread.Start();
        }

        internal JsonObject Request(JsonNode message)
        {
            var type = message["type"].GetValue<string>();
            if (type == "before" && game == null)
            {
                game = message["game_id"].GetValue<string>();
                seatNumber = message["seat"].GetValue<int>();
            }
            else if (type != "handshake")
            {
                if (ended || game == null || type == "before" ||
                    message["game_id"].GetValue<string>() != game ||
                    (type == "decide" && message["seat"].GetValue<int>() != seatNumber))
                    throw new InvalidDataException("Packet belongs to a different game or seat");
                ended = type is "after" or "failure";
            }
            var reply = new TaskCompletionSource<JsonObject>(TaskCreationOptions.RunContinuationsAsynchronously);
            queue.Add((message.ToJsonString(), reply));
            return reply.Task.GetAwaiter().GetResult();
        }

        public void Dispose()
        {
            queue.CompleteAdding();
            thread.Join();
            queue.Dispose();
        }
    }

    private static void Main(string[] args)
    {
        var worker = args[0];
        var loader = AssemblyLoadContext.Default;
        loader.Resolving += (_, name) => loader.LoadFromAssemblyPath(Path.Combine(worker, name.Name + ".dll"));
        var osp = loader.LoadFromAssemblyPath(Path.Combine(worker, "OpenSeat.dll"));
        var agents = Assembly.Load("Agents");
        var provider = agents.GetType("Agents.Inference.InferenceProvider", true);
        var netType = agents.GetType("Agents.Inference.StateValueNet", true);
        var searchType = agents.GetType("Agents.MCTS.TunedSearch", true);
        var search = searchType.GetMethod("Choose").Invoke(null, new object[] { args[2], args[1] });
        var seatType = osp.GetType("OpenSeat.SeatAgent", true);
        var ctor = seatType.GetConstructors()[0];
        var run = seatType.GetMethod("Run");
        var protocol = Console.Out;
        Console.SetOut(TextWriter.Null);
        var net = Activator.CreateInstance(netType, args[1], 1, Enum.Parse(provider, "CPU"), 256);
        var routes = new Dictionary<string, Route>();
        try
        {
            while (Console.ReadLine() is string line)
            {
                var packet = JsonNode.Parse(line);
                var key = packet["route"].GetValue<string>();
                JsonObject response;
                if (packet["message"] is JsonNode message)
                {
                    if (!routes.TryGetValue(key, out var route))
                    {
                        if (routes.Count >= 4 || message["type"].GetValue<string>() != "handshake")
                            throw new InvalidDataException("Expected a new seat handshake");
                        route = new Route(log => ctor.Invoke(new object[] {
                            net, search, 256L, 0.0, log, 16, false, true, false, 1, false, null,
                        }), run);
                        routes.Add(key, route);
                    }
                    response = route.Request(message);
                }
                else if (packet["op"]?.GetValue<string>() == "drop")
                {
                    routes.Remove(key, out var route);
                    route?.Dispose();
                    response = new JsonObject();
                }
                else
                    throw new InvalidDataException("Unknown route operation");
                response["route"] = key;
                protocol.WriteLine(response.ToJsonString());
                protocol.Flush();
            }
        }
        finally
        {
            foreach (var route in routes.Values)
                route.Dispose();
            (net as IDisposable)?.Dispose();
        }
    }
}
