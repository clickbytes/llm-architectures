namespace Warehouse;

public static class WarehouseApi
{
    public static Reply Execute(Lookup request) => LookupHandler.Execute(request);
}
