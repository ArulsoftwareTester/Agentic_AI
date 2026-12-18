using Microsoft.AspNetCore.Mvc;
using System;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("api/[controller]")]
    [ApiController]
    public class HealthController : ControllerBase
    {
        [HttpGet]
        public IActionResult Get()
        {
            return Ok(new { 
                Status = "Healthy", 
                Timestamp = DateTime.Now,
                Version = "1.0.0"
            });
        }

        [HttpGet("ready")]
        public IActionResult Ready()
        {
            return Ok(new { 
                Status = "Ready", 
                Timestamp = DateTime.Now,
                Service = "MCP Test API"
            });
        }

        [HttpGet("live")]
        public IActionResult Live()
        {
            return Ok(new { 
                Status = "Live", 
                Timestamp = DateTime.Now 
            });
        }
    }
}