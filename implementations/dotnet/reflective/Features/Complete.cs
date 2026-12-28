internal static class Complete
{
    const string State = "SELECT state FROM reservations WHERE id=$id";

    [Rule(404, "The reservation exists")]
    static bool Known(long id, Work work) => work.Find(State, ("$id", id)) is string;

    [Rule(409, "The reservation is active")]
    static bool Active(long id, Work work) => work.Find(State, ("$id", id)) is "active";

    [Route("POST", "/reservations/{id:long}/cancel", "Release the reserved units")]
    static Reply Cancel(long id, Work work) => Close(id, "cancel", work);

    [Route("POST", "/reservations/{id:long}/dispatch", "Remove the reserved units from stock")]
    static Reply Dispatch(long id, Work work)
    {
        using var issue = work.Sql("""
            UPDATE stock SET units = units - (SELECT quantity FROM reservations WHERE id=$id)
            WHERE sku = (SELECT sku FROM reservations WHERE id=$id)
            """, ("$id", id));
        issue.ExecuteNonQuery();
        return Close(id, "dispatch", work);
    }

    static Reply Close(long id, string action, Work work)
    {
        using var update = work.Sql("""
            UPDATE reservations SET state=$action WHERE id=$id;
            INSERT INTO history(id, sku, action) SELECT id, sku, state FROM reservations WHERE id=$id;
            """, ("$action", action), ("$id", id));
        update.ExecuteNonQuery();
        return new Reply(204);
    }
}
