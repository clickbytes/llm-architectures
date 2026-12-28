public sealed record Reserve(ReservationInput Input);

internal static class ReserveHandler
{
    public static Reply Execute(Reserve request)
    {
        var (sku, quantity) = request.Input;
        if (string.IsNullOrWhiteSpace(sku) || quantity <= 0) return new Reply(400);
        using var db = Storage.Open();
        using var tx = db.BeginTransaction(deferred: false);
        using var check = db.Sql(Storage.Availability, tx, ("$sku", sku));
        if (check.ExecuteScalar() is not long available) return new Reply(404);
        if (available < quantity) return new Reply(409);
        using var insert = db.Sql("""
            INSERT INTO reservations(sku, quantity, state) VALUES ($sku, $qty, 'active');
            SELECT last_insert_rowid();
            """, tx, ("$sku", sku), ("$qty", quantity));
        var id = (long)insert.ExecuteScalar()!;
        using var log = db.Sql("INSERT INTO history(id, sku, action) VALUES ($id, $sku, 'reserve')",
            tx, ("$id", id), ("$sku", sku));
        log.ExecuteNonQuery();
        tx.Commit();
        return new Reply(201, new Created(id));
    }

    public static void Map(WebApplication app)
    {
        app.MapPost("/reservations", (ReservationInput input) => ReserveHandler.Execute(new Reserve(input)).Http());
    }
}
