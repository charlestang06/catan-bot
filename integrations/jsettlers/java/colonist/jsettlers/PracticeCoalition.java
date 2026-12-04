// SPDX-License-Identifier: GPL-3.0-only
package colonist.jsettlers;

import java.util.Comparator;
import java.util.List;
import soc.game.SOCBoard;
import soc.game.SOCGame;
import soc.game.SOCPlayingPiece;
import soc.game.SOCResourceSet;
import soc.game.SOCTradeOffer;

import static colonist.jsettlers.PlannerView.RESOURCES;
import static colonist.jsettlers.PlannerView.cards;

/** Roles and trade terms for V10 Joke on a local four-seat board. */
final class PracticeCoalition {
    private static final int DISCARD_LIMIT = 7;
    final int human;
    final int carry;

    private PracticeCoalition(int human, int carry) {
        this.human = human;
        this.carry = carry;
    }

    static PracticeCoalition at(SOCGame game) {
        if (!game.isPractice || game.maxPlayers != 4 || game.isGameOptionSet("NT")
                || game.getBoard().getBoardEncodingFormat() != SOCBoard.BOARD_ENCODING_ORIGINAL)
            return null;
        int human = -1;
        for (int seat = 0; seat < game.maxPlayers; seat++) {
            if (game.isSeatVacant(seat))
                return null;
            if (!game.getPlayer(seat).isRobot()) {
                if (human != -1)
                    return null;
                human = seat;
            }
        }
        return human == -1 ? null : new PracticeCoalition(human, (human + 1) % game.maxPlayers);
    }

    SOCTradeOffer nextOffer(SOCGame game, int proposer, int alreadyInvited) {
        SOCTradeOffer best = null;
        for (int partner = 0; partner < game.maxPlayers; partner++) {
            if (!isTeamPair(proposer, partner) || (alreadyInvited & (1 << partner)) != 0)
                continue;
            int feeder = proposer == carry ? partner : proposer;
            SOCResourceSet carryHand = game.getPlayer(carry).getResources();
            SOCResourceSet feederHand = game.getPlayer(feeder).getResources();
            boolean pulling = proposer == carry;
            // Push between the carry's turns only if it can keep the entire resulting
            // hand on a seven. On its own turn it can spend the bulk transfer at once.
            int limit = pulling ? feederHand.getKnownTotal() : DISCARD_LIMIT + 1 - carryHand.getTotal();
            SOCTradeOffer candidate = transfer(game, proposer, partner, carryHand, feederHand, limit);
            if (candidate != null && (best == null || bundleSize(candidate) > bundleSize(best)))
                best = candidate;
        }
        return best;
    }

    private SOCTradeOffer transfer(SOCGame game, int proposer, int partner,
            SOCResourceSet carryHand, SOCResourceSet feederHand, int limit) {
        // Both sides need to pay at least one card. Use the client view's known
        // counts to choose a card the carry can spare and the largest distinct bundle.
        int payment = 0;
        int size = 0;
        int spare = 0;
        for (int resource : RESOURCES) {
            int available = carryHand.getAmount(resource);
            int count = Math.min(limit, feederHand.getKnownTotal() - feederHand.getAmount(resource));
            if (available == 0 || count < 2)
                continue;
            if (count > size || (count == size && available > spare)) {
                size = count;
                spare = available;
                payment = resource;
            }
        }
        if (payment == 0)
            return null;

        SOCResourceSet bundle = new SOCResourceSet();
        // When space is limited, reserve it for ore, wheat and sheep first.
        for (int i = RESOURCES.length - 1; i >= 0 && size > 0; i--) {
            int resource = RESOURCES[i];
            if (resource != payment) {
                int n = Math.min(size, feederHand.getAmount(resource));
                bundle.add(n, resource);
                size -= n;
            }
        }
        SOCResourceSet token = cards(payment, 1);
        boolean[] recipients = new boolean[game.maxPlayers];
        recipients[partner] = true;
        return proposer == carry
                ? new SOCTradeOffer(game.getName(), proposer, recipients, token, bundle)
                : new SOCTradeOffer(game.getName(), proposer, recipients, bundle, token);
    }

    boolean accepts(SOCTradeOffer offer, int recipient) {
        int proposer = offer.getFrom();
        SOCResourceSet token = proposer == carry ? offer.getGiveSet() : offer.getGetSet();
        SOCResourceSet bundle = proposer == carry ? offer.getGetSet() : offer.getGiveSet();
        return isTeamPair(proposer, recipient) && token.getKnownTotal() == 1
                && token.getTotal() == 1 && bundle.getTotal() == bundle.getKnownTotal()
                && bundle.getKnownTotal() >= 2
                && !bundle.contains(token);
    }

    private boolean isTeamPair(int proposer, int partner) {
        return proposer != partner && proposer != human && partner != human
                && (proposer == carry || partner == carry);
    }

    private int bundleSize(SOCTradeOffer offer) {
        return (offer.getFrom() == carry ? offer.getGetSet() : offer.getGiveSet()).getTotal();
    }

    PlannerView.Choice robberMove(SOCGame game, List<PlannerView.Choice> menu) {
        return menu.stream().max(Comparator.comparingInt(choice -> robberScore(game, choice)))
                .orElse(null);
    }

    private int robberScore(SOCGame game, PlannerView.Choice choice) {
        SOCBoard board = game.getBoard();
        int pips = 6 - Math.abs(7 - board.getNumberOnHexFromCoord(choice.target));
        int score = choice.partner == null ? 0 : choice.partner == human ? 10 : -10;
        for (int seat = 0; seat < game.maxPlayers; seat++) {
            int weight = seat == human ? 3 : seat == carry ? -2 : -1;
            for (SOCPlayingPiece piece : game.getPlayer(seat).getPieces()) {
                int type = piece.getType();
                if ((type == SOCPlayingPiece.SETTLEMENT || type == SOCPlayingPiece.CITY)
                        && board.getAdjacentHexesToNode(piece.getCoordinates()).contains(choice.target))
                    score += Math.max(0, pips) * weight * (type == SOCPlayingPiece.CITY ? 2 : 1);
            }
        }
        return score;
    }
}
