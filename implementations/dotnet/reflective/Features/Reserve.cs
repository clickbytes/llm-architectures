internal static class Reserve
{
    [Rule(400, "The SKU is present and the quantity is positive")]
    static bool Valid(ReservationInput input) => !string.IsNullOrWhiteSpace(input.Sku) && input.Quantity > 0;

    [Rule(404, "The SKU exists")]
    static bool Known(ReservationInput input, Work work) =>
        work.Find(Storage.Availability, ("$sku", input.Sku!)) is long;

    [Rule(409, "Enough units are available")]
    static bool Enough(ReservationInput input, Work work) =>
        (long)work.Find(Storage.Availability, ("$sku", input.Sku!))! >= input.Quantity;

    [Route("POST", "/reservations", "Reserve units of one SKU")]
    static Reply Post(ReservationInput input, Work work)
    {
        var id = (long)work.Find("""
            INSERT INTO reservations(sku, quantity, state) VALUES ($sku, $qty, 'active');
            SELECT last_insert_rowid();
            """, ("$sku", input.Sku!), ("$qty", input.Quantity))!;
        using var log = work.Sql("INSERT INTO history(id, sku, action) VALUES ($id, $sku, 'reserve')",
            ("$id", id), ("$sku", input.Sku!));
        log.ExecuteNonQuery();
        return new Reply(201, new Created(id));
    }
}
