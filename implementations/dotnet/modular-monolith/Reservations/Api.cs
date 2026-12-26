namespace Reservations;

public static class ReservationsApi
{
    public static Reply Execute(Reserve request) => ReserveHandler.Execute(request);
    public static Reply Execute(Complete request) => CompleteHandler.Execute(request);
}
