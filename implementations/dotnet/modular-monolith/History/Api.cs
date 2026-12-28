namespace History;

public static class HistoryApi
{
    public static Reply Execute(ListHistory request) => ListHistoryHandler.Execute(request);
}
