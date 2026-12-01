"""Store assignment, dispatch, routing, and batching.

Phase 4 uses a greedy capacitated assignment. It does not claim an optimal
solution. Phase 6 dispatches orders in rolling rounds. Each round is an
integer program solved with HiGHS through SciPy. Trips carry one to three
orders from one store, and drop sequences are enumerated exactly. Each round
is solved exactly for its model, and the day as a whole is not proven optimal.
"""
