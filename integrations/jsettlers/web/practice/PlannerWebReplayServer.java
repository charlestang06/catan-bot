// SPDX-License-Identifier: GPL-3.0-only
package soc.web;

import colonist.jsettlers.PracticeReplayServer;
import java.nio.file.Path;
import java.util.Properties;
import soc.server.SOCGameHandler;

/** Adds the browser's trade confirmation to the existing public Practice replay recorder. */
public final class PlannerWebReplayServer extends PracticeReplayServer {
    private TradeConfirmation confirmations;

    public PlannerWebReplayServer(String socket, Properties settings) {
        super(socket, settings, Path.of(System.getProperty("catan.replayDir")));
    }

    @Override
    protected SOCGameHandler buildGameHandler() {
        confirmations = new TradeConfirmation(this);
        return confirmations;
    }

    public TradeConfirmation confirmations() {
        return confirmations;
    }
}
