import os
import logging
from aiohttp import web
from datetime import datetime
from typing import Optional
from botbuilder.core import (
    TurnContext,
    ConversationState, 
    UserState,
    MemoryStorage,
    Bot,
    BotFrameworkAdapter,
    BotFrameworkAdapterSettings
    )
from botbuilder.core.integration import aiohttp_error_middleware
from aiohttp.web import (
    Request,
    Response,
    json_response,
    WebSocketResponse,
    HTTPMethodNotAllowed,
    HTTPUnauthorized,
)
from botbuilder.schema import Activity, ActivityTypes
from botbuilder.azure import CosmosDbPartitionedStorage, CosmosDbPartitionedConfig
from config import (
    DefaultConfig as CONFIG,
    AzureConfig as AZURE_CONFIG)
from src.utilities import GPTPrompts as gpt_prompts
from src.dialogs.AnalyticsDialog import AnalyticsDialog
from src.bots.TeamsBot import TeamsBot
from aiohttp import web

AZURE_CONFIG.set_environment_variables()

'''
This is the main file for the bot. It contains the main bot message handler, the main function, and the on error handler. 
This sets up the server and routes for the bot, and initializes the bot with the necessary components such as the adapter, bot, and dialog instances.

'''

'''This is the main file for the bot. It contains the main bot message handler, the main function, and the on error handler.'''

# Configure logging
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')


# On error handler
async def on_error(context: TurnContext, error: Exception):
    """Centralized error handling."""
    logging.error(f"on_turn_error: {error}")
    await context.send_activity("The bot encountered an error or bug.")
    await context.send_activity("To continue to run this bot, please fix the bot source code.")
    if context.activity.channel_id == "emulator":
        trace_activity = Activity(
            label="TurnError",
            name="on_turn_error Trace",
            timestamp=datetime.astimezone(datetime.now()),
            type=ActivityTypes.trace,
            value=str(error),
            value_type="https://www.botframework.com/schemas/error",
        )
        await context.send_activity(trace_activity)

async def get_direct_line_secret(_: web.Request) -> web.Response:
    secret = os.getenv('DirectLineSecret')  # Retrieve from environment variables
    if not secret:
        return web.json_response({'error': 'Direct Line Secret not found'}, status=500)
    return web.json_response({'secret': secret})

async def process(ADAPTER: BotFrameworkAdapter, request: Request, bot: Bot, ws_response: WebSocketResponse = None
    ) -> Optional[Response]:
        if not request:
            raise TypeError("request can't be None")
        if not bot:
            raise TypeError("bot can't be None")
        try:
            # WebSocket connect
            if (
                request.method == "GET"
                and ws_response
                and ws_response.can_prepare(request)
            ):
                await ADAPTER._connect(bot, request, ws_response)

            # HTTP POST activity
            elif request.method == "POST":
                # Validate content type
                if "application/json" in request.headers.get("Content-Type", ""):
                    body = await request.json()
                else:
                    # Unsupported media type
                    return Response(status=415)

                # Deserialize the incoming Activity
                activity: Activity = Activity().deserialize(body)

                # Grab the auth header
                auth_header = request.headers.get("Authorization", "")

                # Process the activity
                invoke_response = await ADAPTER.process_activity(
                     activity,auth_header, bot.on_turn
                )

                # Send back the InvokeResponse
                if invoke_response:
                    # Prevent sending 'null' body
                    if invoke_response.body is None:
                        return json_response(status=invoke_response.status)
                    return json_response(
                        data=invoke_response.body,
                        status=invoke_response.status,
                    )

                # Default: accepted with no content
                return Response(status=201)

            else:
                # Method not allowed
                raise HTTPMethodNotAllowed

        except PermissionError:
            # Unauthorized
            raise HTTPUnauthorized


# Main bot message handler
async def messages(req: web.Request) -> web.Response:
    logging.info(f"Processing message...{req}")
    return await process(ADAPTER, req, BOT)

async def index(_):
    return web.FileResponse('webfiles/index.html')
# Create the ADAPTER and BOT identifiers 
global ADAPTER, BOT

# Create state storage (Cosmos if configured, otherwise MemoryStorage)
if os.getenv("COSMOS_DB_ENDPOINT") and os.getenv("COSMOS_DB_KEY"):
    cosmos_settings = CosmosDbPartitionedConfig(
        cosmos_db_endpoint=os.getenv("COSMOS_DB_ENDPOINT", ""),
        auth_key=os.getenv("COSMOS_DB_KEY"),
        container_id=os.getenv("COSMOS_DB_CONTAINER", "bot-state-container"),
        database_id=os.getenv("COSMOS_DB_DATABASE", "bot-state-db"),
        key_suffix=os.getenv("COSMOS_DB_KEY_SUFFIX", "-demo"),
        container_throughput=None,
    )
    storage = CosmosDbPartitionedStorage(cosmos_settings)
else:
    storage = MemoryStorage()

conversation_state = ConversationState(storage)
user_state = UserState(storage)
system_prompt = gpt_prompts.build_sql_prompt

ADAPTER = BotFrameworkAdapter(BotFrameworkAdapterSettings(CONFIG.APP_ID, CONFIG.APP_PASSWORD,CONFIG.APP_TENANTID))
# Override the on_turn_error handler in the adapter to use the on_error function we defined
ADAPTER.on_turn_error = on_error
# Create the MemoryStorage, ConversationState, UserState, and Dialog instances

# Create the AnalyticsDialog instance which has all the sub-dialogs for the bot
DIALOG = AnalyticsDialog(user_state, conversation_state,CONFIG.CONNECTION_NAME, system_prompt,schema_info = None)
# Create the SQLQueryBot instance using the conversation_state, user_state, and DIALOG
BOT = TeamsBot(conversation_state, user_state, DIALOG)
# Create the web app using the aiohttp.web module and add the error middleware used by the adapter for the purpose of error handling
app = web.Application(middlewares=[aiohttp_error_middleware])
# Add routes to the web app
app.router.add_post("/api/messages", messages)
# Add route for the index page
app.router.add_get('/', index)
# Add route to get the Direct Line secret
app.router.add_get('/api/get_direct_line_secret', get_direct_line_secret)

# Setup static route for serving static files (CSS, images, JS, etc.)
app.router.add_static('/', '.', name='static')

if __name__ == "__main__":
    port = int(os.getenv('PORT', 3978))
    try: 
        host = os.getenv('HOST', '0.0.0.0')
        web.run_app(app, host=host, port=port)
    except Exception as e:
        logging.error(f"Error running the app: {e}")
        raise e
