from botbuilder.dialogs import ComponentDialog, DialogContext, DialogTurnResult
from botbuilder.core import BotFrameworkAdapter
from botbuilder.schema import ActivityTypes
import logging

class CancelAndLogoutDialog(ComponentDialog):
    def __init__(self, dialog_id: str, connection_name: str):
        super(CancelAndLogoutDialog, self).__init__(dialog_id)
        self.connection_name = connection_name

    async def on_begin_dialog(
        self, inner_dc: DialogContext, options: object
    ) -> DialogTurnResult:
        result = await self._interrupt(inner_dc)
        if result:
            return result
        logging.info(f"Running on_begin_dialog for {self.id} with options: {options}")
        return await super().on_begin_dialog(inner_dc, options)

    async def on_continue_dialog(
        self, inner_dc: DialogContext
    ) -> DialogTurnResult:
        logging.info(f"Running on_continue_dialog for {self.id}")
        result = await self._interrupt(inner_dc)
        if result:
            return result
        return await super().on_continue_dialog(inner_dc)

    async def _interrupt(self, inner_dc: DialogContext) -> DialogTurnResult:
        """Check for global commands like reset, cancel, logout, etc."""
        # Check if the activity is a message type
        logging.info(f"Running _interrupt for {self.id} with activity type: {inner_dc.context.activity.type}")
        if inner_dc.context.activity.type == ActivityTypes.message:
            # Normalize the text input to lower case and strip whitespace
            text = inner_dc.context.activity.text.strip().lower()
            # GLOBAL cancel
            if text in ("reset", "restart"):
                logging.info("User requested reset.")
                # Clear all state for the conversation
                return await inner_dc.cancel_all_dialogs()
            if text in ("cancel", "stop", "exit", "quit"):
                await inner_dc.context.send_activity("Cancelling.")
                inner_dc.context.turn_state.clear()
                return await inner_dc.cancel_all_dialogs()
            
            if text in ("logout", "sign out", "signoff"):
                # Pull the UserTokenClient from turn_state
                logging.info("User request8ed logout.")
                bot_adapter: BotFrameworkAdapter = inner_dc.context.adapter
                await bot_adapter.sign_out_user(inner_dc.context, self.connection_name)
                await inner_dc.context.send_activity("You have been signed out.")
                return await inner_dc.cancel_all_dialogs()
            
    