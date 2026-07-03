from botbuilder.schema import ChannelAccount
from ..utilities.BotUtilities import get_date
from typing import List
from botbuilder.core import (
    ConversationState,
    UserState,
    TurnContext,
)
from botbuilder.dialogs import Dialog
from ..utilities import DialogHelper
from .AuthBot import AuthBot
import logging

class TeamsBot(AuthBot):
    def __init__(self,
                conversation_state: ConversationState,
                user_state: UserState,
                dialog: Dialog):
        super(TeamsBot, self).__init__(conversation_state, user_state, dialog)
    
    async def on_members_added_activity(
        self, members_added: List[ChannelAccount], turn_context: TurnContext):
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
        

        #Create a function the removes all non alphanumeric characters from a string
    async def on_teams_signin_verify_state(self, turn_context: TurnContext):
        logging.info("Running on_teams_signin_verify_state...")

        # 4) Finally continue the dialog
        await DialogHelper.run_dialog(
            self.dialog,
            turn_context,
            self.conversation_state.create_property("DialogState"),
        )
