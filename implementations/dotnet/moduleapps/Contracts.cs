using System.Text.Json.Serialization;

public sealed record ReservationInput(
    string? Sku,
    [property: JsonNumberHandling(JsonNumberHandling.Strict)] int Quantity);
public sealed record Movement(long Id, string Sku, string Action);
public sealed record Balance(string Sku, long Available);
public sealed record Created(long Id);
public sealed record Reply(int Status)
{
    public IResult Http() => Results.StatusCode(Status);
}
public sealed record Reply<T>(int Status, T? Body = default)
{
    public IResult Http() => Body is null ? Results.StatusCode(Status) : Results.Json(Body, statusCode: Status);
}
