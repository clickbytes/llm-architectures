internal static class ReserveHandler
{
    public static Reply Execute(Reserve request)
    {
        var (sku, quantity) = request.Input;
        if (string.IsNullOrWhiteSpace(sku) || quantity <= 0) return new Reply(400);
        return ReserveRepository.Execute(sku, quantity);
    }
}
