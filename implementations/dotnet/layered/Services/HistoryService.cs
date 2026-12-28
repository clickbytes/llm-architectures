internal static class HistoryService
{
    public static Reply List()
    {
        using var db = new DbSession();
        return new Reply(200, HistoryRepository.List(db));
    }
}
