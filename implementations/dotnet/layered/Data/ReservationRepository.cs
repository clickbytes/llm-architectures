internal static class ReservationRepository
{
    public static long Add(DbSession db, string sku, int quantity, string state)
    {
        using var cmd = db.Sql("""
            INSERT INTO reservations(sku, quantity, state) VALUES ($sku, $qty, $state);
            SELECT last_insert_rowid();
            """, ("$sku", sku), ("$qty", quantity), ("$state", state));
        return (long)cmd.ExecuteScalar()!;
    }

    public static Reservation? Find(DbSession db, long id)
    {
        using var cmd = db.Sql("SELECT sku, quantity, state FROM reservations WHERE id = $id", ("$id", id));
        using var reader = cmd.ExecuteReader();
        return reader.Read()
            ? new Reservation(id, reader.GetString(0), reader.GetInt32(1), reader.GetString(2)) : null;
    }

    public static void SetState(DbSession db, long id, string state)
    {
        using var cmd = db.Sql("UPDATE reservations SET state = $state WHERE id = $id",
            ("$state", state), ("$id", id));
        cmd.ExecuteNonQuery();
    }
}
