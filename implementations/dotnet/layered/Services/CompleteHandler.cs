internal static class CompleteHandler
{
    public static Reply Execute(Complete request)
    {
        return CompleteRepository.Execute(request);
    }
}
