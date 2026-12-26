Storage.Initialize();
var app = WebApplication.CreateBuilder(args).Build();
LookupHandler.Map(app);
ListHistoryHandler.Map(app);
ReserveHandler.Map(app);
CompleteHandler.Map(app);
app.Run();
