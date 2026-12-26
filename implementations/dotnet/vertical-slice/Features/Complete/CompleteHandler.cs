public sealed record Complete(long Id, bool Dispatch);

internal static class CompleteHandler
{
    public static Reply Execute(Complete request)
    {
        using var db = Storage.Open();
        using var tx = db.BeginTransaction(deferred: false);
        using var find = db.Sql("SELECT state FROM reservations WHERE id=$id", tx, ("$id", request.Id));
        if (find.ExecuteScalar() is not string state) return new Reply(404);
        if (state != "active") return new Reply(409);
        if (request.Dispatch)
        {
            using var issue = db.Sql("""
                UPDATE stock SET units = units - (SELECT quantity FROM reservations WHERE id=$id)
                WHERE sku = (SELECT sku FROM reservations WHERE id=$id)
                """, tx, ("$id", request.Id));
            issue.ExecuteNonQuery();
        }
        using var update = db.Sql("""
            UPDATE reservations SET state=$action WHERE id=$id;
            INSERT INTO history(id, sku, action) SELECT id, sku, state FROM reservations WHERE id=$id;
            """, tx, ("$action", request.Dispatch ? "dispatch" : "cancel"), ("$id", request.Id));
        update.ExecuteNonQuery();
        tx.Commit();
        return new Reply(204);
    }

    public static void Map(WebApplication app)
    {
        app.MapPost("/reservations/{id:long}/cancel", (long id) => CompleteHandler.Execute(new Complete(id, false)).Http());
        app.MapPost("/reservations/{id:long}/dispatch", (long id) => CompleteHandler.Execute(new Complete(id, true)).Http());
    }
}
