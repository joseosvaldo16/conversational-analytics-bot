from botbuilder.dialogs import WaterfallStepContext, DialogTurnResult, OAuthPrompt, OAuthPromptSettings, WaterfallDialog
from botbuilder.core import UserState,ConversationState, StatePropertyAccessor, MessageFactory
from openai.types.chat.chat_completion import ChatCompletion
from openai.resources.chat.completions import AsyncCompletions
from .CancelAndLogoutDialog import CancelAndLogoutDialog
from openai.resources.embeddings import AsyncEmbeddings
from botbuilder.schema import Activity, ActivityTypes
from azure.storage.blob.aio import BlobServiceClient
from config import DatabaseConfig as DB_CONFIG
from ..utilities.gpt_prompts import GPTPrompts
from ..models.UserProfile import UserProfile
from ..utilities.BotUtilities import (
    BotUtilities,
    send_adaptive_card_or_download_link,
    clean_sql_query,
    format_sql_query
)
from openai import AsyncOpenAI
from pyodbc import Cursor
import logging
import aioodbc
import pyodbc
import jwt
import os

'''
This class is a component dialog, which is a collection of related dialogs (like a root dialog and its child or sub-dialogs).
The AnalyticsDialog class handles the main conversation flow of the bot. It contains dialogs for authentication and post-authentication interaction.
The sub-dialogs include OAuthPrompt and the MainDialog waterfall.

Dialog Prompts: Dialog prompts provided by the Bot Framework SDK which can perform various tasks such as prompting the user for input, handling authentication, and more.

- OauthPrompt: This is used to handle the authentication process. It prompts the user to sign in and handles the sign-in process.

Waterfall Dialogs: Dialogs that are composed of a series of steps. Each step in the dialog is represented by a function that is called in sequence.
The output of one step is passed as input to the next step. The WaterfallStepContext object is used to pass information between steps.

    - MainDialog: Handles post-authentication interaction such as processing queries or responding to conversational inputs.
    - SignOutDialog: Handles the sign-out process by clearing the user's OAuth token and resetting session data.

'''

class AnalyticsDialog(CancelAndLogoutDialog):
    def __init__(self, user_state:UserState, conversation_state:ConversationState, connection_name:str, system_prompt:str, schema_info:str):
        super(AnalyticsDialog, self).__init__(AnalyticsDialog.__name__,connection_name)
        self.initial_dialog_id = "AuthDialog"
        self.user_state = user_state
        self.conversation_state = conversation_state
        self.connection_name = connection_name
        self.system_prompt = system_prompt
        self.schema_info = schema_info
        self.last_query_results = None
        self.last_query_headers = None
        # Flag to indicate to use previous results for graph generation
        self.use_previous_results_for_graph: bool = False
        self.blob_service_client = BlobServiceClient.from_connection_string(os.getenv('AZURE_STORAGE_CONNECTION_STRING',""))
        self.container_name = "analytics-conversation-history"

        self.handle_query_prompt = GPTPrompts.handle_query_prompt
        
        self.client = AsyncOpenAI(
            base_url= os.getenv("AZURE_OPENAI_ENDPOINT"),
            api_key= os.getenv("AZURE_OPENAI_API_KEY"),

        )
        self.gpt:AsyncCompletions = self.client.chat.completions
        self.embedder:AsyncEmbeddings = self.client.embeddings
        self.BotUtils = BotUtilities(self.blob_service_client, self.container_name, self.gpt, self.embedder)
        self.conversation_state:ConversationState = conversation_state
        self.user_state:UserState = user_state
        self.user_profile_accessor = user_state.create_property("UserProfile")
        self.user_state_accessor:StatePropertyAccessor = user_state.create_property("UserState")
        self.user_query_accessor:StatePropertyAccessor = conversation_state.create_property("UserQuery")
        self.conversation_data_accessor:StatePropertyAccessor = conversation_state.create_property("ConversationData")

         # Configure OAuthPrompt with connection settings
        self.oauth_settings = OAuthPromptSettings(
            connection_name=connection_name,
            text="Please sign in",
            title="Sign in",
            timeout=300000,  # Adjust as needed
            end_on_invalid_message=False

        )
        self.add_dialog(OAuthPrompt(OAuthPrompt.__name__, self.oauth_settings))

        # WaterfallDialog for handling authentication
        self.add_dialog(WaterfallDialog("AuthDialog", [
            self.prompt_for_login_step,
            self.handle_login_step,
        ]))

        # Main dialog for handling post-authentication interaction
        self.add_dialog(WaterfallDialog("MainDialog", [
            self.handle_message_step,
            self.run_query_step,
            self.process_results_step
        ]))

 

    async def prompt_for_login_step(self, step: WaterfallStepContext):
        '''
        This function is called when the user needs to log in. It prompts the user for login using the OAuthPrompt.
        params:
        step: WaterfallStepContext
        
        returns: DialogTurnResult (begin_dialog)
        '''
        
        logging.info("Running prompt_for_login...")
        logging.info(step.context.activity.channel_id)
        user_query = step.context.activity.text
        await self.user_query_accessor.set(step.context, user_query)
        return await step.begin_dialog("OAuthPrompt")

        #This is called after the user has signed in or after the OAuthPrompt has been skipped 
    
    async def handle_login_step(self, step: WaterfallStepContext):
        '''
        This function is called after the user has signed in or after the OAuthPrompt has been skipped. It checks if the user has been authenticated
        and if so, it sets the user state to authenticated and proceeds to the MainDialog. If the user is not authenticated, it prompts the user to sign in again.

        params:
        step: WaterfallStepContext

        returns: DialogTurnResult (replace_dialog, or begin_dialog)
        '''

        logging.info("Running handle_login...")
        logging.info(f"Token Response: {step.result}")
        token_response = step.result
        token = None

        if isinstance(token_response, dict):
            token = token_response.get('token')
        else:
            token = token_response.token if token_response else None
        
        if token:
            step.context.turn_state['token'] = token
            user_state = await self.user_state_accessor.get(step.context, {})
            user_state = user_state or {}
            state_changed = False
            #if authenticated state is already set as True, keep it as is, else set it to True
            if "authenticated" not in user_state or not user_state["authenticated"]:
                user_state["authenticated"] = True
                state_changed = True
            await self.user_state_accessor.set(step.context, user_state)
            # Decode the token to extract user information
            decoded_token = jwt.decode(token, options={"verify_signature": False})
            user_name = decoded_token.get('name')
            logging.info(f"Authenticated user: {user_name}")
            await self.user_profile_accessor.set(step.context, UserProfile(user_name))
            if state_changed:
                await step.context.send_activity(f"You are now signed in as {user_name}.")
                state_changed = False
            # Proceed to MainDialog or specific post-authentication step
            return await step.replace_dialog("MainDialog")

        await step.context.send_activity("You are not authenticated. Please sign in first.")
        return await step.begin_dialog('AuthDialog',{})

    async def handle_message_step(self, step: WaterfallStepContext) -> None:
        '''
        This function is called when the user sends a message. It checks if the user input is a logout command, and if so, it begins the SignOutDialog.
        If the user input is not a logout command, it sends a typing activity to the user and processes the user input using the GPT model.
        params:
        step: WaterfallStepContext

        returns: DialogTurnResult (handle_query, or chat_with_gpt)
        '''

        logging.info("Running handle_message...")
        user_input = await self.user_query_accessor.get(step.context, step.context.activity.text)
        await step.context.send_activity(Activity(type=ActivityTypes.typing))
        conversationID = step.context.activity.conversation.id
        logging.info(f"Conversation ID: {conversationID}")
        logging.info(f"\n\nUser Input from user_query_accessor: {user_input}\n\n")
        self.schema_info = await self.BotUtils.fetch_schema_info(user_input)
        conversation: list = await self.conversation_data_accessor.get(step.context,[])
        if not isinstance(conversation, list):
             conversation = []
        logging.info(f"\n\nConversation history: {conversation}\n\n")
        conversation = [msg for msg in conversation if isinstance(msg, dict) and "role" in msg and "content" in msg]
        last_messages:list = conversation[-8:] if (len(conversation) > 7) else conversation
        
        update_user_input:ChatCompletion = await self.gpt.create(messages = [{"role": "system", "content": GPTPrompts.prompt_retrieve_input_from_followup.format(conversation_history = last_messages)}, {"role": "user", "content": f'User Input: {user_input}'}],
                                                  model="gpt-4.1-mini",
                                                  temperature=0.0)
        logging.info(f"\n\nUpdating User Input: {user_input}")
        user_input = update_user_input.choices[0].message.content.strip()
        logging.info(f"User input updated to: {user_input}\n\n")
        
        #Get the schema info for the user input
        handle_query_prompt = self.handle_query_prompt.format(
            schema_info=self.schema_info,
            database_context=GPTPrompts.database_context,
            conversation_history=str(last_messages),
        )
        message_payload:list = conversation + [{"role": "system", "content": handle_query_prompt},
                                        {"role": "user", "content": f'User input: {user_input}'}]
        result:ChatCompletion = await self.gpt.create(messages=message_payload,
                                             model="gpt-4.1-mini",
                                             temperature=0.5)
        gpt_response = result.choices[0].message.content.strip()
        #append user input but not the system prompt to the conversation history
        conversation.append({"role": "user", "content": user_input})
        await self.conversation_data_accessor.set(step.context, conversation)
        step.options['conversationID'] = conversationID
        step.options['initial_query'] = user_input
        
        if gpt_response.lower() in ("handle_query") or "handle_query" in gpt_response.lower():
            return await self.handle_query(step, user_input)
        elif "chat_with_gpt" in gpt_response.lower(): 
            return await self.chat_with_gpt(step, user_input)
        elif "handle_query" in gpt_response.lower(): 
            return await self.handle_query(step, user_input)
        else: 
            return await self.handle_graph_request(step, user_input)

        
    async def handle_graph_request(self, step: WaterfallStepContext, user_input:str):
        card = await self.BotUtils.build_chart_attachment(user_input, self.last_query_results, self.last_query_headers)
        if not card:
            await step.context.send_activity("I don't have recent results to chart yet. Ask a data question first.")
            return await step.end_dialog()
        await step.context.send_activity(Activity(type=ActivityTypes.message, attachments=[card]))
        return await step.end_dialog()
    ## Function to handle the user query
    async def handle_query(self, step: WaterfallStepContext, initial_query) -> None:
        '''
        This function is called when the user needs to run an SQL query. It processes the user query and checks if any filters need clarification.
        params:
        step: WaterfallStepContext
        initial_query: str

        returns: DialogTurnResult (PromptForClarificationDialog)
        '''

        logging.info("\n\nRunning handle_query...\n\n")
        logging.info(f"\n\n\Initial Query: {initial_query}\n\n")
        #Set the initial query and conversation id in the main dialog step options
        step.options['initial_query'] = initial_query
        step.options['conversationID'] = step.context.activity.conversation.id

        has_filters = await self.BotUtils.has_filters(initial_query)
        filters = []
        if has_filters:
            filters = await self.BotUtils.extract_filter_values(initial_query)

        logging.info(f"\n\nQuery has filters: {has_filters}: {filters}\n\n")

        try:
            await step.context.send_activity("Processing your request...")
            if has_filters and filters:
                context = await self.BotUtils.build_filter_context(initial_query, filters)
                if context:
                    initial_query = f"{initial_query} {context}"
                    step.options['initial_query'] = initial_query
            #Move to the step after the next
            return await step.next(initial_query)
        except Exception as e:
            logging.error(f"Error handling query: {e}")
            await step.context.send_activity(f"Sorry, there was an error processing your request: {e}")
            return await step.end_dialog()
        


    async def run_query_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        '''
        Gets the updated query from the previous step or the initial query from the step
        options if no filter values wer updated. It the passes the query to the run_query function to execute the query.
        which creates the SQL query, executes it, and validates it. The results are then processed and displayed to the user.

        params:
        step: WaterfallStepContext

        returns: DialogTurnResult (next step)
        '''
        logging.info("Running run_query_step...")
        await step.context.send_activity("Running query...")
        # Get the user input from the previous step if the result is not -1 else get the initial query from the step options
        initial_query = step.result if step.result != -1 else step.options['initial_query']
        #run the query and get the sql query and results
        sql_query, results = await self.run_query(step, initial_query, self.system_prompt)
        return await step.next((sql_query, results, initial_query))
    
    async def process_results_step(self, step: WaterfallStepContext) -> DialogTurnResult:
        # Notify user we’re working…
        #check if we are using previous results for graph generation
        chart_attachment = None
        if self.use_previous_results_for_graph and self.last_query_results is not None:
            logging.info("Using previous results for graph generation.")
            sql_query = "Using previous results."
            results = self.last_query_results
            query_to_process = step.options["initial_query"]
            headers = self.last_query_headers
             # Build chart if asked
            chart_attachment = await self.BotUtils.build_chart_attachment(
                query_to_process, results, headers
            )

        else:
            logging.info("Processing new query results.")

        await step.context.send_activities([
            MessageFactory.text("Processing & Saving Results..."),
            Activity(type=ActivityTypes.typing)
        ])

        # Unpack what came in
        sql_query, results, query_to_process = step.result
        formatted_sql = format_sql_query(sql_query)

        # Extract headers & save everything
        headers = await self.BotUtils.extract_headers(
            step.options["initial_query"],
            sql_query,
            results,
            self.schema_info
        )
        user_profile = await self.user_profile_accessor.get(step.context)
        download_url = await self.BotUtils.extract_and_save_results(
            step.options["conversationID"],
            query_to_process,
            sql_query,
            results,
            headers,
            user_profile
        )

        # Otherwise, format the full result cards
        client = step.context.activity.channel_id
        try:
            attachments = self.BotUtils.format_cards(
                client, query_to_process, sql_query,
                results, headers, download_url,
                chart_attachment, formatted_sql
            )
        except Exception as e:
            logging.error(f"Card formatting error: {e}")
            await step.context.send_activity(
                "Sorry, there was an error formatting the results for display."
            )
            return await step.end_dialog()

        # Send cards (and possibly fallback download link)
        messages = [MessageFactory.attachment(a) for a in attachments]
        await send_adaptive_card_or_download_link(
            step, messages, download_url, query_to_process, formatted_sql
        )

        # Continue with explanation + retry logic
        conversation = await self.conversation_data_accessor.get(step.context) or []
        if not isinstance(conversation, list):
             conversation = []
        explanation = await self.BotUtils.explain_results(conversation, self.schema_info)
        await step.context.send_activity(explanation)
        return await step.end_dialog()
        
    async def chat_with_gpt(self,step: WaterfallStepContext, user_input: str) -> DialogTurnResult:
        '''
        This function is used to chat with the GPT model. It appends the user input and system prompt that
        asks gpt to give a conversational response. If the response includes or indicates that an SQL query
        is need to be run, the the handle_query function is called. Otherwise, the response is appended to the user
        
        params:
        step: WaterfallStepContext
        user_input: str

        returns: DialogTurnResult (end_dialog, or handle_query)
        
        '''
        logging.info("Running chat_with_gpt...")
        await step.context.send_activity(Activity(type=ActivityTypes.typing))
        conversation:list = await self.conversation_data_accessor.get(step.context)
        message = []
        #Append the system prompt to the message 
        message.append({"role": "system", "content": GPTPrompts.chat_with_gpt_prompt.format(schema_info=self.schema_info, database_context = GPTPrompts.database_context)})
        #Append the user input to the message
        message.append({"role": "user", "content": user_input})
        #Append the conversation history to the message
        message = conversation + message
        #Invoke the GPT model with the message + conversation history
        response:ChatCompletion = await self.gpt.create(messages = message, model="gpt-4.1-mini", temperature=0.5)
        gpt_response = response.choices[0].message.content.strip()
        # Else, append the response to the conversation history and send the response to the user then end the dialog
        conversation.append({"role": "assistant", "content": gpt_response})
        #Set the conversation history to the updated conversation
        await self.conversation_data_accessor.set(step.context, conversation)
        #Send the response to the user
        await step.context.send_activity(gpt_response)
        return await step.end_dialog()
    
    async def run_query(self, step: WaterfallStepContext, initial_query, sys_prompt:str):
        '''
        This function is used to run the SQL query. It first validates the query and then re-executes the query if necessary.
        It also saves the conversation history to the conversation state.

        params:
        step: WaterfallStepContext
        initial_query: str
        sys_prompt: str

        returns: Tuple (str, List[pyodbc.Row])

        '''
        if self.use_previous_results_for_graph and self.last_query_results is not None:
            logging.info("Using previous query results for graph generation.")
            sql_string = "\n\nUsing previous query results.\n\n"
            return sql_string, self.last_query_results
        logging.info(f"Running query")
        query = initial_query
        logging.info(f"Initial Query: {query}")
        sys_prompt = sys_prompt.format(schema_info=self.schema_info)
        conversation:list = await self.conversation_data_accessor.get(step.context, [])
        logging.info(f"Conversation History: {conversation}")
        conversation.append({"role": "user", "content": query})
        message = [{"role": "system", "content": sys_prompt},{"role": "user", "content": query}]
        response = await self.BotUtils.get_sql_query(message_text=message)
        #If 'Invalid' in response, then exit and stop all dialogs except the base AnalyticsDialog. 
        #Then print the response to the console the response to the user. When user types response a new main dialog should trigger
        sql_query = clean_sql_query(response)
        logging.info(f"\n\nSQL Query:\n{sql_query}\n\n")
        sql_string = f"\n\n{sql_query}\n\n"

        # Establish a persistent database connection
        async with aioodbc.connect(dsn=DB_CONFIG.CONN_STR) as conn:
            results = None
            try:
                cursor: Cursor 
                async with conn.cursor() as cursor:
                    await cursor.execute(sql_query)
                    results = await cursor.fetchall()
            except pyodbc.Error as e:
                logging.error(f"Error running SQL query: {e}")
                results = f"Error running SQL query: {e}"

            # Validate the SQL query regardless of the initial execution outcome
            await step.context.send_activity("Validating...")
            val_sql_query, val_sql_string = await self.BotUtils.validate_sql_query(query, sql_query, results, schema_info=self.schema_info)

            # Re-execute the validated query if it's different from the original
            final_results = None
            action_taken = "Validation only"
            final_sql_string = val_sql_string
            if val_sql_query != sql_query:
                try:
                    async with conn.cursor() as cursor:
                        await cursor.execute(val_sql_query)
                        final_results = await cursor.fetchall()
                    action_taken = "Re-executed with validated SQL"
                except pyodbc.Error as e:
                    logging.error(f"Error running validated SQL query: {e}")
                    final_results = f"Error running validated SQL query: {e}"
            else:
                final_results = results
                final_sql_string = sql_string

                        # Save final query results and headers for potential reuse in graph generation
            self.last_query_results = final_results
            # Assume headers are extracted using your existing method
            self.last_query_headers = await self.BotUtils.extract_headers(query, sql_query, final_results, self.schema_info)

            if len(final_results) > 15 and type(final_results[0]) == pyodbc.Row:
                conversation.append({"role": "system", "content": f"Result of SQL Query: {final_results[:15]}"})
            else:
                conversation.append({"role": "system", "content": f"Result of SQL Query: {final_results}"})
            logging.info(f"{action_taken}: {final_sql_string}")
             # Save the conversation details to a file
            await self.conversation_data_accessor.set(step.context, conversation)
            return final_sql_string, final_results



