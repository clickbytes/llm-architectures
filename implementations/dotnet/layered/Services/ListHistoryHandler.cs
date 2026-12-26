internal static class ListHistoryHandler
{
    public static Reply Execute(ListHistory request)
    {
        return ListHistoryRepository.Execute(request);
    }
}
