internal static class Lookup
{
    [Rule(404, "The SKU exists")]
    static bool Known(string sku, Work work) => work.Find(Storage.Availability, ("$sku", sku)) is long;

    [Route("GET", "/stock/{sku}", "Units of one SKU that can still be reserved")]
    static Reply Get(string sku, Work work) =>
        new(200, new Balance(sku, (long)work.Find(Storage.Availability, ("$sku", sku))!));
}
