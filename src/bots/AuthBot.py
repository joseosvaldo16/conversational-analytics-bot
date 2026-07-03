from botbuilder.schema import ChannelAccount
from ..utilities.BotUtilities import get_date
from .AnalyticsBot import AnalyticsBot
from botbuilder.dialogs import Dialog
from ..utilities import DialogHelper
from botbuilder.core import (
    ConversationState,
    UserState,
    TurnContext,
)
from typing import List
import logging


class AuthBot(AnalyticsBot):

    """
    AuthBot is a subclass of AnalyticsBot that is specifically designed for authentication and authorization.
    It inherits all the functionalities from AnalyticsBot and adds authentication capabilities.
    """
    def __init__(self,
                 conversation_state: ConversationState,
                 user_state: UserState,
                 dialog: Dialog):
        """
        Initializes the AuthBot with conversation state, user state, and dialog.
        
        params:
            conversation_state (ConversationState): The state of the conversation.
            user_state (UserState): The state of the user.
            dialog (Dialog): The dialog to be used in the bot.
        """
        super(AuthBot, self).__init__(conversation_state, user_state, dialog)

    async def on_members_added_activity(self, members_added: List[ChannelAccount], turn_context: TurnContext):
        """
        Handles the event when members are added to the conversation.
        
        params:
            members_added (List[ChannelAccount]): List of accounts that were added to the conversation.
            turn_context (TurnContext): The context for the current turn of conversation.
        """
        
        logging.info(f"on_members_added_activity triggered")
        for new_member in members_added:
            if new_member.id != turn_context.activity.recipient.id:  # Skip the bot itself
                date = await get_date()
                # Send a welcome message to the new user
                await turn_context.send_activity(
                    "Welcome! Ask a question about orders, products, customers, or stores to get started. "
                    "If you'd like results formatted differently, tell me and I'll adjust."
                )
                await turn_context.send_activity(
                    f"Notice: Demo data is current through the end of {date}."
                )

                
    async def on_token_response_event(self, turn_context: TurnContext):
        #get teh token from the token response event and set it to the turn state
        logging.info("Running on_token_response_event...")

        await DialogHelper.run_dialog(
            dialog=self.dialog,
            turn_context = turn_context,
            accessor= self.conversation_state.create_property("DialogState")
        )
