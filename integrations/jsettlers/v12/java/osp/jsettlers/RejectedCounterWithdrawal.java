// SPDX-License-Identifier: GPL-3.0-or-later
// Colonist RL desktop Practice changes, December 2026.
package osp.jsettlers;

import soc.game.SOCTradeOffer;

/** Each brain can send CLEAROFFER only for its own physical seat and over its ordered connection. */
final class RejectedCounterWithdrawal
{
    private SOCTradeOffer lastSent;

    boolean handle(SOCTradeOffer rejected, Runnable clearOwnOffer)
    {
        if (rejected == null)
            return false;
        if (lastSent != rejected)
        {
            clearOwnOffer.run();
            lastSent = rejected;
        }
        // The physical clear can still be in flight. Wait for the next referee observation.
        return true;
    }
}
