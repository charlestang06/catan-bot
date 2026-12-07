Python API reference
====================

These Python types let the simulator, bots, and adapters describe the same game.
Start with :class:`~colonist_rl.contracts.Observation` for what a seat can see
and :class:`~colonist_rl.contracts.Action` for a choice it can make. The
:class:`~colonist_rl.dynamic_market.Market` tracks player offers and payments
in the simulator. See the :doc:`turn guide <architecture>` for the order in
which a bot receives a view, chooses, and gets an updated view.

The source link beside each documented object opens its definition in GitHub.

Read an offer from either seat
------------------------------

In the :doc:`turn example <architecture>`, the bot offers one ore for
one brick. Every hand or payment uses the same five slots, in wood, brick,
sheep, wheat, and ore order. The offer stores its terms from the proposer’s
perspective. Use ``for_player`` to read them from either seat.

.. code-block:: python

   from colonist_rl.contracts import TradeOffer

   brick = (0, 1, 0, 0, 0)
   ore = (0, 0, 0, 0, 1)
   offer = TradeOffer("example", proposer=0, recipient=2, give=ore, receive=brick)

   assert offer.for_player(0) == (ore, brick)
   assert offer.for_player(2) == (brick, ore)

``colonist_rl.contracts``
-------------------------

The observation and action types shared by the simulator, policies, and
adapters. Resource vectors store counts in wood, brick, sheep, wheat, and ore
order. Trade offer baskets are oriented to the proposer.

.. automodule:: colonist_rl.contracts
   :members:
   :undoc-members:
   :member-order: bysource

``colonist_rl.board``
---------------------

Hex topology and rules as immutable Python records. A board identifies tiles,
vertices, and edges by integer index.

.. automodule:: colonist_rl.board
   :members:
   :undoc-members:
   :member-order: bysource

``colonist_rl.dynamic_market``
------------------------------

The simulator market manages offers, responses, and settlements for one game.
Policies propose a price and audience using :class:`~colonist_rl.dynamic_market.QuoteRequest`.
The game loop owns the :class:`~colonist_rl.dynamic_market.Market` and serializes its calls.

.. automodule:: colonist_rl.dynamic_market
   :members:
   :undoc-members:
   :member-order: bysource
