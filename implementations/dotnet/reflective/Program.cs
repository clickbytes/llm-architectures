Storage.Initialize();
var builder = WebApplication.CreateBuilder(args);
builder.Services.AddScoped<Work>();
var app = builder.Build();
Kit.Map(app);
app.Run();
