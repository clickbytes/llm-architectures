internal static class LookupHandler
{
    public static Reply Execute(Lookup request)
    {
        return LookupRepository.Execute(request);
    }
}
