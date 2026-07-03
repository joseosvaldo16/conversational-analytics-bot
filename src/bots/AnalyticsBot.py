import os
from botbuilder.core import ConversationState, TurnContext, UserState
from botbuilder.core.teams import TeamsActivityHandler
from azure.storage.blob.aio import BlobServiceClient
from ..utilities.dialog_helper import DialogHelper
from ..utilities import BotUtilities
from ..dialogs import AnalyticsDialog
import logging


'''This file contains the AnalyticsBot class, which is the main bot class for the bot application.
 It contains the main bot message handler, the main function, and the on error handler.'''
class AnalyticsBot(TeamsActivityHandler):

    def __init__(self, conversation_state: ConversationState, user_state: UserState , dialog):
        super(AnalyticsBot, self).__init__()
        self.conversation_state = conversation_state
        self.user_state = user_state
        self.dialog:AnalyticsDialog = dialog
        self.oauth_settings = self.dialog.oauth_settings
        self.container_created = False
        self.blob_service_client = BlobServiceClient.from_connection_string(conn_str=os.getenv('AZURE_STORAGE_CONNECTION_STRING'))
        self.container_name = "analytics-conversation-history"
        self.BotUtils = BotUtilities(blob_service_client=self.blob_service_client, container_name=self.container_name,gpt = None,embedder=None)
    
    async def on_message_activity(self, turn_context: TurnContext):
        logging.info(f"Running on_message_activity with input:{turn_context.activity.text}")
        #Process the current user message
        user_input = turn_context.activity.text
        await self.dialog.user_query_accessor.set(turn_context, user_input)
        await DialogHelper.run_dialog(self.dialog, turn_context, self.conversation_state.create_property("DialogState"))
            

    async def on_turn(self, turn_context: TurnContext):
        logging.info(f'''-On turn triggered- \nActivity Type: {turn_context.activity.type} \nActivityName: {turn_context.activity.name}, Activity TurnState Values: {turn_context.activity.text}''')
        #Check if container is initialized, if not, initialize it
        if not self.container_created:
            self.container_created = await self.BotUtils.init_container()
            if not self.container_created:
                logging.error("Container not created successfully.")

        if turn_context.activity.type == "message":
            if 'reset' in turn_context.activity.text.lower() or 'restart' in turn_context.activity.text.lower() or 'clear' in turn_context.activity.text.lower():
                logging.info("User requested reset.")
                # Clear all state for the conversation
                await turn_context.send_activity("Conversation State Reset")
                if self.conversation_state and self.dialog.conversation_data_accessor:
                    self.dialog.conversation_data_accessor = self.conversation_state.create_property("ConversationData")
                    await self.dialog.conversation_data_accessor.delete(turn_context)
                    await self.conversation_state.clear_state(turn_context)
                    await self.dialog.conversation_data_accessor.set(turn_context, [])
                    logging.info("Conversation data cleared")
        await super().on_turn(turn_context)
        logging.info(f"super().on_turn completed for activity type: {turn_context.activity.type}")
        await self.conversation_state.save_changes(turn_context, False)
        await self.user_state.save_changes(turn_context, False)
