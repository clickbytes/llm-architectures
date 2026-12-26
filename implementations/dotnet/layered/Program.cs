Storage.Initialize();
var app = WebApplication.CreateBuilder(args).Build();
Inventory.Map(app);
app.Run();
