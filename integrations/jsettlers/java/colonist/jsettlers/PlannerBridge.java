// SPDX-License-Identifier: GPL-3.0-only
package colonist.jsettlers;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

/** One request at a time over a private stdio connection to one seated Python policy. */
final class PlannerBridge implements AutoCloseable {
    private final Process worker;
    private final BufferedReader input;
    private final BufferedWriter output;
    private final ExecutorService reader = Executors.newSingleThreadExecutor(task -> {
        Thread thread = new Thread(task, "catan-planner-reader");
        thread.setDaemon(true);
        return thread;
    });

    PlannerBridge() throws IOException {
        worker = new ProcessBuilder(System.getProperty("catan.python", "python3"),
                "-u", "-m", "colonist_rl.adapters.jsettlers")
                .redirectError(ProcessBuilder.Redirect.INHERIT).start();
        input = new BufferedReader(new InputStreamReader(worker.getInputStream(), StandardCharsets.UTF_8));
        output = new BufferedWriter(new OutputStreamWriter(worker.getOutputStream(), StandardCharsets.UTF_8));
    }

    int[] choose(Object[] request) throws Exception {
        return reader.submit(() -> {
            StringBuilder message = new StringBuilder();
            appendJson(message, request);
            output.write(message.toString());
            output.newLine();
            output.flush();
            String reply = input.readLine();
            if (reply == null)
                throw new EOFException("Python planner exited");
            return Arrays.stream(reply.split(" ")).mapToInt(Integer::parseInt).toArray();
        }).get(120, TimeUnit.SECONDS);
    }

    // Requests contain only fixed action/phase names and integer data.
    private static void appendJson(StringBuilder out, Object value) {
        if (value instanceof Object[]) {
            Object[] array = (Object[]) value;
            out.append('[');
            for (int i = 0; i < array.length; i++) {
                if (i > 0)
                    out.append(',');
                appendJson(out, array[i]);
            }
            out.append(']');
        } else if (value instanceof int[]) {
            out.append(Arrays.toString((int[]) value));
        } else if (value instanceof String) {
            out.append('"').append(value).append('"');
        } else if (value instanceof Integer || value instanceof Boolean || value == null) {
            out.append(value);
        } else {
            throw new IllegalArgumentException("Unexpected request value " + value.getClass());
        }
    }

    @Override
    public void close() {
        worker.destroyForcibly();
        reader.shutdownNow();
    }
}
