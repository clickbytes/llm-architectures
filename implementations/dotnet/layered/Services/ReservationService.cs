internal static class ReservationService
{
    public static Reply Reserve(ReservationInput input)
    {
        var (sku, quantity) = input;
        if (string.IsNullOrWhiteSpace(sku) || quantity <= 0) return new Reply(400);
        using var db = new DbSession();
        using var tx = db.BeginTransaction();
        if (StockRepository.Available(db, sku) is not long available) return new Reply(404);
        if (available < quantity) return new Reply(409);
        var id = ReservationRepository.Add(db, sku, quantity, "active");
        HistoryRepository.Add(db, id, sku, "reserve");
        tx.Commit();
        return new Reply(201, new Created(id));
    }

    public static Reply Cancel(long id) => Complete(id, "cancel");

    public static Reply Dispatch(long id) => Complete(id, "dispatch");

    public static Reply History()
    {
        using var db = new DbSession();
        return new Reply(200, HistoryRepository.List(db));
    }

    private static Reply Complete(long id, string action)
    {
        using var db = new DbSession();
        using var tx = db.BeginTransaction();
        var reservation = ReservationRepository.Find(db, id);
        if (reservation is null) return new Reply(404);
        if (reservation.State != "active") return new Reply(409);
        if (action == "dispatch") StockRepository.Withdraw(db, reservation.Sku, reservation.Quantity);
        ReservationRepository.SetState(db, reservation.Id, action);
        HistoryRepository.Add(db, reservation.Id, reservation.Sku, action);
        tx.Commit();
        return new Reply(204);
    }
}
