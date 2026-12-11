"""Read the bank, turn prompt, and public player counters rendered beside the canvas."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ...contracts import RESOURCES, ZERO, TradeOffer, resource_vector
from ..errors import PerceptionError
from .canvas_counter import WILDCARD_DRAFT_CARD
from .logs import LogSnapshot, normalize_snapshot
from .semantics import VisiblePlayerName, project_row
from .trade_terms import TradeBasket

READ_LEDGER = """
    (root, includeNodes = false) => {
        const visible = node => node?.checkVisibility({
            opacityProperty: true, visibilityProperty: true,
        });
        const rendered = (parent, selector) =>
            [...parent.querySelectorAll(selector)].filter(visible);
        const text = node => visible(node) ? node.innerText.trim() : null;
        const promptText = node => text(node)?.replace(/\\s+/g, ' ') ?? null;
        const icon = image => visible(image) ?
            image.currentSrc.split('/').at(-1).split('.')[0] : null;
        const color = image => {
            if (!visible(image)) return null;
            const classes = [...image.parentElement.classList];
            const marker = classes.findIndex(name => name.startsWith('hasBackground-'));
            const candidate = marker > 0 && classes[marker - 1].match(/^([a-z][a-z0-9]*)-/);
            if (candidate && candidate[1] !== 'container') return candidate[1];
            return classes.map(name => name.split('-')[0])
                .find(name => ['red', 'blue', 'orange', 'green', 'black'].includes(name)) ?? null;
        };
        const readCounters = container => Array.from(container?.children || [])
            .filter(visible).map(entry => [
                icon(rendered(entry, 'img')[0]), text(entry),
            ]);
        const phase = rendered(root, '[class*="currentStatus-"]');
        const status = phase.map(entry => ({
            text: promptText(entry.querySelector('[class*="messageContainer-"]')),
            color: color(rendered(entry, 'img')[0]),
            clock: text(entry),
        }));
        const bank = rendered(root, '#bank-container [class*="cardRow-"]');
        const inventory = rendered(root, '#player-card-inventory');
        const holdings = (container, countUnnumbered = false,
                          cards = rendered(container, '[class*="cardContainer-"]'), assetOf = icon) => {
            const stacks = new Map();
            for (const card of cards) {
                const count = text(card) || (countUnnumbered ? '1' : '');
                if (!count) continue;
                const stack = card.closest('[class*="cardStackContainer-"]');
                const key = stack && container.contains(stack) ? stack : card;
                const entries = stacks.get(key) || [];
                const image = rendered(card, 'img')[0];
                entries.push([assetOf(image), count]);
                stacks.set(key, entries);
            }
            return [...stacks.values()].flatMap(entries => {
                // Lower cards in a rendered fan show their running stack counts.
                if (entries.length > 1 && entries.every(([asset, count], i) =>
                    asset === entries[0][0] && /^\\d+$/.test(count) &&
                    (i === 0 || Number(count) > Number(entries[i - 1][1])))) {
                    return [entries.at(-1)];
                }
                return entries;
            });
        };
        const tradeAsset = image => {
            const asset = icon(image);
            const label = image?.alt.trim().toLowerCase();
            if (['card_rescardback', 'card_any_resource', 'card_anyresource'].includes(asset)
                || ['any resource', 'any resource card', 'wildcard', '?'].includes(label)) {
                return 'any-resource';
            }
            return asset;
        };
        const tradeHoldings = container => container
            ? holdings(container, true, rendered(container, '[class*="cardContainer-"]'), tradeAsset)
            : [];
        const disabledControl = ':disabled, [aria-disabled="true"], [inert]';
        const center = (element, allowExposedEdge = false) => {
            if (!visible(element) || element.closest(disabledControl)) return null;
            const rect = element.getBoundingClientRect();
            const candidates = [[.5, .5]];
            if (allowExposedEdge) candidates.push([.3, .35], [.7, .35], [.3, .65], [.7, .65]);
            for (const [horizontal, vertical] of candidates) {
                const x = Math.round(rect.left + rect.width * horizontal);
                const y = Math.round(rect.top + rect.height * vertical);
                const hit = document.elementFromPoint(x, y);
                if (element.contains(hit) && !hit.closest(disabledControl)) return [x, y];
            }
            return null;
        };
        const button = element => {
            const graphic = rendered(element, 'img[class*="iconWrapper-"], img[class*="buttonIcon-"]')[0];
            return [
                element.id, icon(graphic),
                graphic && !graphic.closest('[class*="foregroundDisabled-"], [class*="faded-"]')
                    ? center(element, true) : null,
                text(element),
            ];
        };
        const composer = rendered(root, '[class*="tradeCreatorProposalContainer-"]');
        const development = [];
        const seenCardPanels = new Set();
        const cardTitles = ['Knight', 'Year of Plenty', 'Monopoly', 'Road Building'];
        const cardDialogs = rendered(root, 'div,span,h2,h3,p').filter(el =>
            el.childElementCount === 0 && cardTitles.includes(text(el)));
        for (const title of cardDialogs) {
            for (let panel = title.parentElement; panel !== root; panel = panel.parentElement) {
                if (panel.querySelector('#player-card-inventory')) break;
                const checks = rendered(panel, '[class*="actionButton-"], [class*="confirmButton-"], button')
                    .map(button).filter(([, asset]) => asset === 'icon_check');
                if (checks.length !== 1) continue;
                if (seenCardPanels.has(panel)) break;
                seenCardPanels.add(panel);
                const resources = rendered(panel, '[class*="cardContainer-"]').flatMap(el => {
                    const asset = icon(rendered(el, 'img')[0]);
                    if (!['card_lumber', 'card_brick', 'card_wool', 'card_grain', 'card_ore'].includes(asset))
                        return [];
                    return [{asset, el, rect: el.getBoundingClientRect()}];
                });
                const top = Math.min(...resources.map(item => item.rect.top));
                const picker = item => item.rect.top - top < item.rect.height * .45;
                development.push({
                    title: text(title), confirm: checks[0][2],
                    picks: holdings(panel, true, resources.filter(item => !picker(item)).map(item => item.el)),
                    choices: resources.filter(picker).map(({asset,el}) => [asset, center(el)]),
                });
                break;
            }
        }
        const messages = rendered(root, '[class*="feedMessage-"]');
        const seatButton = '[class*="avatarAndPoints-"] button[aria-haspopup="dialog"]';
        const avatars = rendered(root, seatButton + ' img[alt="bot"], '
            + seatButton + ' img[alt="Player avatar"]');
        const guestColor = color(avatars.find(img => img.alt === 'Player avatar'
            && img.closest('button').parentElement.parentElement.querySelector('[class*="currentUser-"]')));
        const robbery = [];
        if (status.some(item => item.text === 'Select Player to Rob')) {
            const prompts = rendered(root, 'p,span,div').filter(el =>
                el.childElementCount === 0 && text(el) === 'Choose a player to steal 1 random card');
            for (const prompt of prompts) {
                for (let panel = prompt.parentElement; panel !== root; panel = panel.parentElement) {
                    const choices = rendered(panel, 'img[alt="bot"], img[alt="Player avatar"]')
                        .filter(img => color(img) && color(img) !== guestColor);
                    const checks = rendered(panel,
                        '[class*="actionButton-"], [class*="confirmButton-"], button')
                        .map(button).filter(([, asset]) => asset === 'icon_check');
                    if (choices.length < 2 || checks.length !== 1) continue;
                    const items = choices.map(img => {
                        const control = img.closest('[class*="playerOption-"], button') || img.parentElement;
                        const selected = [...control.classList, ...control.parentElement.classList]
                            .some(name => name.startsWith('selected-'));
                        return [color(img), center(control), selected];
                    });
                    robbery.push({choices: items, confirm: checks[0][2]});
                    break;
                }
            }
        }
        const discard = [];
        if (status.some(item => item.text === 'Select Cards to Discard')) {
            const heading = /^Discard Cards\\s*\\((\\d+)\\s*\\/\\s*(\\d+)\\)$/;
            const labels = rendered(root, 'p,span,div,h2,h3').filter(el =>
                el.childElementCount === 0 && heading.test(text(el) || ''));
            for (const label of labels) {
                const counts = text(label).match(heading);
                for (let panel = label.parentElement; panel !== root; panel = panel.parentElement) {
                    if (panel.querySelector('#player-card-inventory')) break;
                    const checks = rendered(panel, '[class*="actionButton-"], [class*="confirmButton-"], button')
                        .map(button).filter(([, asset]) => asset === 'icon_check');
                    if (checks.length !== 1) continue;
                    discard.push({
                        picked: Number(counts[1]), required: Number(counts[2]),
                        selected: holdings(panel), confirm: checks[0][2],
                        choices: inventory.flatMap(inv => rendered(inv, '[class*="cardContainer-"]')
                            .map(el => [icon(rendered(el, 'img')[0]), center(el, true)])),
                    });
                    break;
                }
            }
        }
        const offerNodes = [];
        const offerColor = half => {
            // The right side may carry several other players' response markers.
            const portraits = rendered(half, ':scope > [class*="leftContainer-"]');
            if (portraits.length > 1) return null;
            const owner = portraits[0] ?? half;
            const avatars = rendered(owner, 'img[alt="Player avatar"], img[alt="bot"]');
            const images = avatars.length ? avatars : rendered(owner, 'img[alt]');
            const colors = [...new Set(images.map(color).filter(Boolean))];
            return colors.length === 1 ? colors[0] : null;
        };
        const offerRows = rendered(root, '[class*="gameTradeOffersWrapper-"] '
            + '[class*="givingHalfContainer-"]').flatMap(give => {
                for (let row = give.parentElement; row && !row.matches(
                    '[class*="gameTradeOffersWrapper-"]'); row = row.parentElement) {
                    const receive = rendered(row, '[class*="receivingHalfContainer-"]');
                    if (receive.length !== 1 || rendered(row, '[class*="givingHalfContainer-"]')
                        .length !== 1) continue;
                    const buttons = rendered(row, '[class*="tradeButton-"]');
                    if (!buttons.length) continue;
                    const giver = offerColor(give);
                    const receiver = offerColor(receive[0]);
                    // The row is displayed from the guest's perspective.
                    const incoming = giver === guestColor && receiver && receiver !== guestColor;
                    offerNodes.push(row);
                    return [{
                        proposer: incoming ? receiver : giver,
                        give: tradeHoldings(incoming ? receive[0] : give),
                        receive: tradeHoldings(incoming ? give : receive[0]),
                        recipient: incoming ? guestColor : null,
                        responses: rendered(row, 'img[alt="Trade accepted"], img[alt="Trade rejected"]')
                            .flatMap(marker => {
                                for (let parent = marker.parentElement; parent !== row;
                                     parent = parent.parentElement) {
                                    const marks = rendered(parent,
                                        'img[alt="Trade accepted"], img[alt="Trade rejected"]');
                                    const players = rendered(parent,
                                        'img[alt="Player avatar"], img[alt="bot"]').map(color)
                                        .filter(Boolean);
                                    if (marks.length !== 1 || players.length > 1) break;
                                    if (players.length === 1) return [[players[0],
                                        marker.alt === 'Trade accepted' ? 'willing' : 'rejected']];
                                }
                                return [];
                            }),
                        replies: incoming ? buttons.flatMap(btn => {
                            const bg = icon(rendered(btn, 'img[class*="backgroundImage-"]')[0]);
                            const [, asset, point] = button(btn);
                            return bg === 'bg_button_trade' && point
                                && (asset === 'icon_check' || asset === 'icon_x') ? [[asset, point]] : [];
                        }) : [],
                        counter: incoming ? buttons.flatMap(btn => {
                            const [, asset, point] = button(btn);
                            const label = btn.getAttribute('aria-label') || btn.getAttribute('title');
                            return point && (label === 'Create Counter Offer'
                                || ['icon_pencil', 'icon_edit', 'icon_trade_counter'].includes(asset))
                                ? [point] : [];
                        }) : [],
                        withdraw: buttons.flatMap(btn => {
                            const bg = icon(rendered(btn, 'img[class*="backgroundImage-"]')[0]);
                            const [, asset, point] = button(btn);
                            return !incoming && bg === 'bg_button_trade' && asset === 'icon_x' && point
                                ? [point] : [];
                        }),
                        partners: buttons.flatMap(btn => {
                            const background = icon(rendered(btn, 'img[class*="backgroundImage-"]')[0]);
                            if (!background?.startsWith('bg_button_')) return [];
                            const partner = background.slice('bg_button_'.length);
                            if (!avatars.some(image => color(image) === partner)) return [];
                            const [, asset, point] = button(btn);
                            return [[partner, asset, point]];
                        }),
                    }];
                }
                return [];
            });
        const inFeed = (node, tradePost) => {
            if (node.nodeType === Node.TEXT_NODE) {
                return [{kind: 'text', text: node.textContent}];
            }
            if (!visible(node)) return [];
            if (node.tagName === 'IMG') {
                const alt = tradePost && tradeAsset(node) === 'any-resource' ? 'Any Resource' : node.alt;
                return [{kind: 'icon', alt}];
            }
            return [...node.childNodes].flatMap(child => inFeed(child, tradePost));
        };
        const state = {
            status,
            turnClocks: rendered(root, '[class*="actionButtonContainer-"] [class*="timer-"]')
                .map(text).filter(Boolean),
            victory: status.length === 1 && status[0].text === 'Game End'
                && Array.from(root.querySelectorAll('h1,h2,h3,div,span,p')).some(el =>
                    el.childElementCount === 0 && text(el) === 'Victory!!!'),
            standings: status.length === 1 && status[0].text === 'Game End'
                ? rendered(root, '[class*="tabContent-"] [class*="row-"]').flatMap(row => {
                    const score = text(row.querySelector(':scope > [class*="victoryPoint-"]'));
                    const name = text(row.querySelector(':scope > [class*="playerInfo-"] [class*="name-"]'));
                    return name && score ? [[name, score]] : [];
                }) : [],
            bank: bank.flatMap(readCounters),
            inventory: inventory.map(inv => holdings(inv, true)),
            cardTools: inventory.flatMap(inv => rendered(inv, '[class*="cardContainer-"]')
                .map(el => [icon(rendered(el, 'img')[0]), center(el, true)])),
            development,
            counterClosed: rendered(root, 'div,span,p').some(el =>
                el.childElementCount === 0 && text(el) === 'Original trade closed'),
            offerRefused: rendered(root, 'div,span,p').some(el =>
                el.childElementCount === 0 && text(el) === 'No one has wanted resource'),
            composer: composer.map(dialog => {
                const wrapper = dialog.closest('[class*="tradeCreatorContainer-"]');
                const offered = dialog.querySelector('[class*="proposalOfferedHalfContainer-"]');
                const wanted = dialog.querySelector('[class*="proposalWantedHalfContainer-"]');
                const picker = wrapper?.querySelector('[class*="wantedCardSelectorContainer-"]');
                return {
                    give: tradeHoldings(offered),
                    receive: tradeHoldings(wanted),
                    giveButtons: rendered(wrapper, '#player-card-inventory [class*="cardContainer-"]')
                        .map(el => [icon(rendered(el, 'img')[0]), center(el, true)]),
                    receiveButtons: picker ? rendered(picker, '[class*="cardContainer-"]')
                        .map(el => [icon(rendered(el, 'img')[0]), center(el)]) : [],
                    giveDraft: offered ? rendered(offered, '[class*="cardContainer-"]')
                        .map(el => [tradeAsset(rendered(el, 'img')[0]), center(el)]) : [],
                    receiveDraft: wanted ? rendered(wanted, '[class*="cardContainer-"]')
                        .map(el => [tradeAsset(rendered(el, 'img')[0]), center(el)]) : [],
                };
            }),
            toolbar: rendered(root, '[class*="actionButton-"]').map(button),
            roll: center(root.querySelector('#roll-dice-button [class*="diceWrapper-"]')),
            robbery,
            discard,
            offers: offerRows,
            feed: messages.filter(row => !row.closest('[class*="chatContainer-"]')).map(row => {
                const line = row.innerText.replace(/\\s+/g, ' ');
                const tradePost = /(?: wants to give\\b| proposed counter offer to .+?,\\s*offering\\b)/.test(line);
                return {tokens: Array.from(row.children)
                    .filter(part => part.matches('[class*="messagePart-"], [class*="messageWithTooltip-"]'))
                    .flatMap(part => inFeed(part, tradePost))};
            }),
            guestNames: messages.flatMap(row => {
                if (!row.querySelector('img[alt="Player avatar"]')) return [];
                const author = row.querySelector('[class*="messagePart-"] > span:first-child');
                return author?.style.fontWeight === '600' && text(author) ? [text(author)] : [];
            }),
            players: avatars.map(image => {
                const identity = image.closest('button').parentElement.parentElement;
                const [, cards, metrics] = identity.parentElement.children;
                const counter = (parent, ...ids) => {
                    if (!parent) return null;
                    const images = rendered(parent, 'img').filter(img => ids.includes(icon(img)));
                    if (images.length !== 1) return null;
                    // The numeric label is in the same counter as the icon.
                    const img = images[0];
                    for (let row = img.parentElement; row !== parent; row = row.parentElement) {
                        const value = text(row);
                        if (/^\\d+$/.test(value)) return value;
                    }
                    return null;
                };
                return {
                    color: color(image),
                    name: text(identity.querySelector('[class*="username-"]'))
                        || text(identity.parentElement.querySelector('[class*="username-"]')),
                    guest: image.alt === 'Player avatar'
                        && Boolean(identity.querySelector('[class*="currentUser-"]')),
                    points: text(identity.querySelector('[class*="victoryPoints-"]')),
                    cards: counter(cards, 'card_rescardback', 'card_rescardoverlimit'),
                    development: counter(cards, 'card_devcardback'),
                    army: counter(metrics, 'icon_largest_army', 'icon_largest_army_highlight'),
                    road: counter(metrics, 'icon_longest_road', 'icon_longest_road_highlight'),
                };
            }),
        };
        return includeNodes ? {state, offerNodes} : state;
    }
"""

_CARD_ORDER = ("lumber", "brick", "wool", "grain", "ore", "devcardback")
PLAYER_COLORS = ("red", "blue", "orange", "green", "black")
_COLORS = frozenset(PLAYER_COLORS)
_WILDCARD_ASSETS = frozenset(("any-resource", "card_rescardback", "card_any_resource", "card_anyresource"))
_RESOURCE_ASSETS = tuple(f"card_{name}" for name in _CARD_ORDER[:-1])
_DEVELOPMENT_ASSETS = (
    "card_knight",
    "card_yearofplenty",
    "card_monopoly",
    "card_roadbuilding",
    "card_victorypoint",
)
_EMPTY_FEED = LogSnapshot(())


@dataclass(frozen=True)
class CanvasPlayer:
    color: str
    guest: bool
    points: int
    cards: int
    development: int
    army: int
    road: int
    name: str | None = None


@dataclass(frozen=True)
class CanvasComposer:
    give: tuple[int, ...]
    receive: tuple[int, ...]
    give_buttons: tuple[tuple[int, tuple[float, float]], ...]
    receive_buttons: tuple[tuple[int, tuple[float, float]], ...]
    give_draft: tuple[tuple[int, tuple[float, float]], ...] = ()
    receive_draft: tuple[tuple[int, tuple[float, float]], ...] = ()
    give_any: int = 0
    receive_any: int = 0

    @property
    def exact(self):
        return not (self.give_any or self.receive_any)


@dataclass(frozen=True)
class CanvasButton:
    asset: str
    point: tuple[float, float] | None
    stock: int | None = None
    control_id: str = ""


@dataclass(frozen=True)
class CanvasOffer:
    proposer: str
    give: tuple[int, ...]
    receive: tuple[int, ...]
    willing: tuple[tuple[str, tuple[float, float]], ...]
    row_id: str | None = None
    withdraw: tuple[float, float] | None = None
    recipient: str | None = None
    replies: tuple[tuple[str, tuple[float, float]], ...] = ()
    responses: tuple[tuple[str, str], ...] = ()
    counter: tuple[float, float] | None = None
    give_any: int = 0
    receive_any: int = 0

    @property
    def exact(self):
        return not (self.give_any or self.receive_any)

    def concrete_offer(self, ids, *, visible_price=None):
        """Use a complete row or exact terms from a separately verified control."""
        if self.row_id is None or self.recipient is None or (visible_price is None and not self.exact):
            return None
        if visible_price is None:
            give, receive = self.give, self.receive
        else:
            try:
                give, receive = map(resource_vector, visible_price)
            except (TypeError, ValueError):
                return None
            if any(g > 19 or r > 19 or (g and r) for g, r in zip(give, receive, strict=True)):
                return None
        if not self.contains_price(give, receive):
            return None
        return TradeOffer(self.row_id, ids[self.proposer], ids[self.recipient], give, receive)

    def contains_price(self, give, receive):
        return TradeBasket(self.give, self.give_any).matches(give) and TradeBasket(
            self.receive, self.receive_any,
        ).matches(receive)


@dataclass(frozen=True)
class CanvasRobbery:
    choices: tuple[tuple[str, tuple[float, float] | None, bool], ...]
    confirm: tuple[float, float] | None


@dataclass(frozen=True)
class CanvasDiscard:
    required: int
    selected: tuple[int, ...]
    choices: tuple[tuple[int, tuple[float, float]], ...]
    confirm: tuple[float, float] | None


@dataclass(frozen=True)
class CanvasDevelopment:
    title: str
    picks: tuple[int, ...]
    choices: tuple[tuple[int, tuple[float, float]], ...]
    confirm: tuple[float, float] | None


@dataclass(frozen=True)
class CanvasLedger:
    prompt: str
    turn_color: str
    bank: tuple[int, ...]
    deck: int
    players: tuple[CanvasPlayer, ...]
    hand: tuple[int, ...] | None = None
    development: tuple[int, ...] | None = None
    toolbar: tuple[CanvasButton, ...] = ()
    roll: tuple[float, float] | None = None
    composer: CanvasComposer | None = None
    feed: LogSnapshot = _EMPTY_FEED
    offers: tuple[CanvasOffer, ...] = ()
    winner_color: str | None = None
    robbery: CanvasRobbery | None = None
    discard: CanvasDiscard | None = None
    card_tools: tuple[tuple[int, tuple[float, float]], ...] = ()
    card_dialog: CanvasDevelopment | None = None
    unreserved_hand: tuple[int, ...] | None = None
    counter_closed: bool = False
    offer_refused: bool = False
    winner_score: int | None = None
    bank_visible: bool = True
    deck_visible: bool = True
    displayed_bank: tuple[int | None, ...] | None = None
    turn_seconds: int | None = field(default=None, compare=False)


def _number(value, upper):
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
        raise PerceptionError("a required game counter is missing")
    number = int(value)
    if number > upper:
        raise PerceptionError("a displayed game counter exceeds the base game's supply")
    return number


def _public_score(value, guest):
    if guest and isinstance(value, str):
        private = re.fullmatch(r"(\d+)\s+\((\d+)\)", value)
        if private:
            public = _number(private[1], 20)
            if not 0 <= _number(private[2], 20) - public <= 5:
                raise PerceptionError("the private score exceeds the victory card supply")
            return public
    return _number(value, 20)


def _opening_bank(feed, held):
    distributed = dict.fromkeys(RESOURCES, 0)
    recipients = set()
    for row in feed.rows:
        label = "".join(token.value for token in row.tokens if token.kind == "text")
        match = re.fullmatch(r"(.+?) received starting resources\s*", label.strip())
        if match is None:
            continue
        recipient = match[1]
        cards = [token.resource for token in row.tokens if token.kind == "icon"]
        if recipient in recipients or not 1 <= len(cards) <= 3 or None in cards:
            return None
        recipients.add(recipient)
        for card in cards:
            distributed[card] += 1
    if sum(distributed.values()) == held:
        return tuple(19 - distributed[resource] for resource in RESOURCES)
    return None


def _bank_counts(counts, players, hand, prompt, feed):
    bank = [
        None if display in (None, "") else _number(display, 19)
        for _, display in counts[:-1]
    ]
    deck_display = counts[-1][1]
    deck = None if deck_display in (None, "") else _number(deck_display, 25)
    opening = (
        prompt in ("Place Settlement", "Place Road")
        or prompt.endswith((" is Placing Settlement", " is Placing Road"))
    )
    missing = [index for index, count in enumerate(bank) if count is None]
    if missing:
        held = sum(player.cards for player in players)
        inferred = _opening_bank(feed, held) if opening else None
        if inferred is not None and all(
            count is None or count == expected
            for count, expected in zip(bank, inferred, strict=True)
        ):
            bank = list(inferred)
            missing = []
        remaining = 95 - held - sum(count for count in bank if count is not None)
        upper = [19 - hand[index] if hand is not None else 19 for index in missing]
        if not 0 <= remaining <= sum(upper):
            raise PerceptionError("the visible hands and bank counts do not conserve resources")
        # Spread the unknown holdings evenly, bounded by the guest's known hand.
        for index, limit in zip(missing, upper, strict=True):
            bank[index] = limit
        for _ in range(sum(upper) - remaining):
            index = max(missing, key=bank.__getitem__)
            bank[index] -= 1
    if deck is None:
        # Held development cards and played knights are public. Other already
        # played development cards may be outside the visible feed.
        deck = 25 if opening else 25 - sum(player.development + player.army for player in players)
        if deck < 0:
            raise PerceptionError("visible development counters exceed the base game's supply")
    return tuple(bank), deck


def parse_ledger(raw, *, previous_turn_color=None) -> CanvasLedger:
    prompts = {
        (" ".join((status["text"] or "").split()), status["color"])
        for status in raw["status"]
        if (status["text"] or "").strip()
    }
    if len(prompts) != 1:
        raise PerceptionError("the live turn prompt is not unique")
    ((prompt, color),) = prompts
    clock_labels = raw.get("turnClocks") or tuple(status.get("clock") for status in raw["status"])
    clocks = {
        int(minutes) * 60 + int(seconds)
        for label in clock_labels
        for minutes, seconds in re.findall(r"(?<!\d)(\d{1,2}):([0-5]\d)(?!\d)", label or "")
    }
    turn_seconds = next(iter(clocks)) if len(clocks) == 1 else None
    counts = raw["bank"]
    if tuple(icon for icon, _ in counts) != tuple(f"card_{name}" for name in _CARD_ORDER):
        raise PerceptionError("the displayed bank card labels have changed")
    rows = raw["players"]
    roster = {row["color"] for row in rows}
    if (
        len(rows) != 4
        or len(roster) != 4
        or None in roster
        or sum(row["guest"] for row in rows) != 1
    ):
        raise PerceptionError("the displayed player colors and guest seat could not be verified")
    rival_names = {row.get("name") for row in rows if not row["guest"]}
    guest_names = set(raw.get("guestNames", ())) - rival_names
    players = tuple(
        CanvasPlayer(
            row["color"],
            row["guest"],
            _public_score(row["points"], row["guest"]),
            _number(row["cards"], 95),
            _number(row["development"], 25),
            _number(row["army"], 14),
            _number(row["road"], 15),
            row.get("name")
            or (next(iter(guest_names)) if row["guest"] and len(guest_names) == 1 else None),
        )
        for row in rows
    )
    guest = next(player for player in players if player.guest)
    offers = tuple(_visible_offer(row, roster) for row in raw.get("offers", ()))
    # This fixed notice follows the rolling game log in every capture.
    # Keeping it at the end makes a newly appended game row look like a gap.
    notice = [{"kind": "text", "text": "Chat is being monitored. Please be respectful."}]
    feed = normalize_snapshot([row for row in raw.get("feed", ()) if row["tokens"] != notice])
    if color is None and prompt in ("Your Turn", "Answer Trade", "Roll Dice"):
        # These prompts address the local player even if the avatar is
        # momentarily absent. The roster still has to identify one guest.
        color = guest.color
    if prompt.endswith(" Answering Trade") and any(
        row.exact and row.proposer == guest.color and row.recipient is None and row.withdraw is not None
        for row in offers
    ):
        # The banner can show the respondent while the guest's posted offer
        # still owns the turn. Only the host of that offer can withdraw it.
        prompt, color = "Players Answering Trade", guest.color
    if color is None and prompt == "Players Answering Trade":
        color = _trade_turn_color(players, guest, offers, feed, previous_turn_color=previous_turn_color)
    if color is None and prompt == "Other Players Discarding":
        roll = _latest_visible_roll(players, feed)
        if roll is not None and roll.actor is not None and sum(roll.dice) == 7:
            color = players[roll.actor].color
    if color is None and prompt != "Game End":
        raise PerceptionError(f"the live turn player color is missing for {prompt!r}")
    if color not in roster:
        if prompt != "Game End":
            raise PerceptionError("the live turn color does not match the roster")
        color = guest.color
    composer = _composer(raw.get("composer", []))
    discard_panels = raw.get("discard", ())
    if len(discard_panels) > 1 or (discard_panels and composer is not None):
        raise PerceptionError("there are overlapping resource selection panels")
    discard = _discard(discard_panels[0]) if discard_panels else None
    draft = composer.give if composer else discard.selected if discard else ZERO
    hand, development, unreserved_hand = _inventory(raw["inventory"], guest, draft)
    bank, deck = _bank_counts(counts, players, hand, prompt, feed)
    toolbar = tuple(
        CanvasButton(
            asset,
            tuple(point) if point is not None else None,
            _number(stock, 15) if stock and stock.isdecimal() else None,
            control_id,
        )
        for control_id, asset, point, stock in raw.get("toolbar", ())
        if asset
    )
    roll = raw.get("roll")
    winner = None
    winner_score = None
    if prompt == "Game End":
        leaders = [player.color for player in players if player.points >= 10]
        if raw.get("victory"):
            winner = guest.color
        elif len(leaders) == 1:
            winner = leaders[0]
        standings = raw.get("standings", ())
        if len(standings) == 4 and len({name for name, _ in standings}) == 4:
            winners = [(name, _number(score, 20)) for name, score in standings
                       if isinstance(score, str) and score.isascii() and score.isdecimal() and int(score) >= 10]
            if len(winners) == 1:
                name, score = winners[0]
                matching = [p.color for p in players if p.name == name and p.points <= score]
                if len(matching) == 1 and winner in (None, matching[0]):
                    winner, winner_score = matching[0], score
    dialogs = raw.get("robbery", ())
    if len(dialogs) > 1:
        raise PerceptionError("more than one robber victim dialog is visible")
    robbery = _robbery(dialogs[0]) if dialogs else None
    panels = raw.get("development", ())
    if len(panels) > 1:
        raise PerceptionError("more than one development-card dialog is visible")
    tools = tuple(
        (_DEVELOPMENT_ASSETS.index(asset), tuple(point))
        for name, point in raw.get("cardTools", ())
        if point is not None and (asset := _development_asset(name)) is not None
    )
    card_dialog = _card_dialog(panels[0]) if panels else None
    return CanvasLedger(
        prompt,
        color,
        bank,
        deck,
        players,
        hand,
        development,
        toolbar,
        tuple(roll) if roll is not None else None,
        composer,
        feed,
        offers,
        winner,
        robbery,
        discard,
        tools,
        card_dialog,
        unreserved_hand,
        raw.get("counterClosed", False),
        raw.get("offerRefused", False),
        winner_score,
        all(value not in (None, "") for _, value in counts[:-1]),
        counts[-1][1] not in (None, ""),
        tuple(None if value in (None, "") else int(value) for _, value in counts[:-1]),
        turn_seconds,
    )


def _card_dialog(panel):
    choices = tuple(
        (_RESOURCE_ASSETS.index(asset), tuple(point))
        for asset, point in panel["choices"]
        if asset in _RESOURCE_ASSETS and point is not None
    )
    confirm = panel["confirm"]
    return CanvasDevelopment(
        panel["title"],
        _counts(panel["picks"], _RESOURCE_ASSETS, 19),
        choices,
        tuple(confirm) if confirm is not None else None,
    )


def _discard(panel):
    required = panel["required"]
    selected = _counts(panel["selected"], _RESOURCE_ASSETS, 19)
    if type(required) is not int or not 1 <= required <= 47 or sum(selected) != panel["picked"]:
        raise PerceptionError("the discard panel's card counts disagree")
    choices = tuple(
        (_RESOURCE_ASSETS.index(asset), tuple(point))
        for asset, point in panel["choices"]
        if point is not None and asset in _RESOURCE_ASSETS
    )
    confirm = panel["confirm"]
    return CanvasDiscard(
        required, selected, choices, tuple(confirm) if confirm is not None else None
    )


def _robbery(dialog):
    choices = tuple(
        (color, tuple(point) if point is not None else None, selected)
        for color, point, selected in dialog["choices"]
    )
    if (
        len(choices) < 2
        or len({color for color, _, _ in choices}) != len(choices)
        or (sum(selected for _, _, selected in choices) > 1)
    ):
        raise PerceptionError("robber victim choices are ambiguous")
    confirm = dialog["confirm"]
    return CanvasRobbery(choices, tuple(confirm) if confirm is not None else None)


def _trade_turn_color(players, guest, offers, feed, *, previous_turn_color=None):
    if any(
        row.proposer == guest.color and row.recipient is None and row.withdraw is not None
        for row in offers
    ):
        # The guest's withdraw control identifies their posted primary offer.
        return guest.color
    proposers = {row.proposer for row in offers if row.recipient == guest.color}
    roll = _latest_visible_roll(players, feed)
    if roll is not None and roll.actor is not None and players[roll.actor].color in proposers:
        return players[roll.actor].color
    # The latest roll can scroll out while several offers are answered.
    # An earlier named opponent turn still corroborates the matching offer.
    if (
        any(player.color == previous_turn_color and not player.guest for player in players)
        and (not proposers or previous_turn_color in proposers)
    ):
        return previous_turn_color
    return None


def _latest_visible_roll(players, feed):
    names = tuple(VisiblePlayerName(p.name, seat) for seat, p in enumerate(players) if p.name)
    for row in reversed(feed.rows):
        roll = project_row(row, names).candidate
        if roll is not None and roll.kind == "roll":
            return roll
    return None


def _visible_offer(row, roster=_COLORS):
    proposer = row["proposer"]
    give = _trade_basket(row["give"])
    receive = _trade_basket(row["receive"])
    if proposer not in roster or not all(sum(b.known) + b.wildcards for b in (give, receive)):
        raise PerceptionError("the trade row's owner or exact terms are unresolved")
    willing = tuple(
        (color, tuple(point))
        for color, icon, point in row["partners"]
        if color != proposer and icon == "icon_check" and point is not None
    )
    if len({color for color, _ in willing}) != len(willing):
        raise PerceptionError("the trade row repeats a willing partner")
    withdraw = row.get("withdraw", ())
    recipient = row.get("recipient")
    if recipient is not None and (recipient not in roster or recipient == proposer):
        raise PerceptionError("the visible offer recipient is unresolved")
    replies = tuple((asset, tuple(point)) for asset, point in row.get("replies", ()))
    if len({asset for asset, _ in replies}) != len(replies):
        raise PerceptionError("the same reply control appears twice on one trade row")
    responses = tuple(tuple(response) for response in row.get("responses", ()))
    if len({color for color, _ in responses}) != len(responses):
        raise PerceptionError("the same player has multiple responses on a trade row")
    counters = row.get("counter", ())
    if len(counters) > 1:
        raise PerceptionError("multiple counter controls appear on the same trade row")
    return CanvasOffer(
        proposer,
        give.known,
        receive.known,
        willing,
        row.get("row_id"),
        tuple(withdraw[0]) if len(withdraw) == 1 else None,
        recipient,
        replies,
        responses,
        tuple(counters[0]) if counters else None,
        give.wildcards,
        receive.wildcards,
    )


def _trade_basket(rows):
    known = []
    wildcards = 0
    supply = 19 * len(_RESOURCE_ASSETS)
    for asset, display in rows:
        if asset in _WILDCARD_ASSETS:
            count = _number(display, supply)
            if not count:
                raise PerceptionError("a visible wildcard must represent at least one card")
            wildcards += count
        else:
            known.append((asset, display))
    cards = _counts(known, _RESOURCE_ASSETS, 19)
    if sum(cards) + wildcards > supply:
        raise PerceptionError("the displayed trade basket exceeds the base game's supply")
    return TradeBasket(cards, wildcards)


def _counts(rows, order, maximum, *, skip_unknown=False):
    cards = {}
    for asset, display in rows:
        if asset not in order:
            if skip_unknown:
                continue
            raise PerceptionError("the composer contains an unsupported card")
        if asset in cards:
            raise PerceptionError("a visible card count is ambiguous")
        cards[asset] = _number(display, maximum)
    return tuple(cards.get(asset, 0) for asset in order)


def _inventory(containers, guest, draft):
    if len(containers) != 1:
        return None, None, None
    unreserved = _counts(containers[0], _RESOURCE_ASSETS, 19, skip_unknown=True)
    named_cards = ((_development_asset(asset), count) for asset, count in containers[0])
    development = _counts(named_cards, _DEVELOPMENT_ASSETS, 25, skip_unknown=True)
    hand = tuple(n + g for n, g in zip(unreserved, draft, strict=True))
    if sum(unreserved) == guest.cards:
        # A settled or refused draft may remain visible after its cards return
        # to the inventory. The public count prevents counting them twice.
        hand = unreserved
    return (
        hand if sum(hand) == guest.cards else None,
        development if sum(development) == guest.development else None,
        unreserved if any(draft) and sum(unreserved) != guest.cards else None,
    )


def _development_asset(asset):
    if not isinstance(asset, str):
        return None
    face = re.sub(r"[^a-z]", "", asset.lower())
    for prefix in ("developmentcard", "devcard", "card"):
        if face.startswith(prefix):
            face = face[len(prefix) :]
            break
    names = ("knight", "yearofplenty", "monopoly", "roadbuilding", "victorypoint")
    if face in ("vp", "victorypoints"):
        face = "victorypoint"
    return f"card_{face}" if face in names else None


def _composer(rows):
    if not rows:
        return None
    if len(rows) != 1:
        raise PerceptionError("more than one trade composer is visible")
    (row,) = rows

    def buttons(key, *, draft=False):
        return tuple(
            (WILDCARD_DRAFT_CARD if asset == "any-resource" else _RESOURCE_ASSETS.index(asset), tuple(point))
            for asset, point in row.get(key, ())
            if point is not None and (asset in _RESOURCE_ASSETS or (draft and asset == "any-resource"))
        )

    give, receive = (_trade_basket(row[side]) for side in ("give", "receive"))
    return CanvasComposer(
        give.known,
        receive.known,
        buttons("giveButtons"),
        buttons("receiveButtons"),
        buttons("giveDraft", draft=True),
        buttons("receiveDraft", draft=True),
        give.wildcards,
        receive.wildcards,
    )
