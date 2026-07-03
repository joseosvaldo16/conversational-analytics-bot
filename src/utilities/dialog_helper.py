from botbuilder.dialogs import DialogSet, DialogTurnStatus,DialogContext, Dialog
from botbuilder.core import TurnContext, StatePropertyAccessor
import logging
class DialogHelper:
    @staticmethod
    async def run_dialog(
        dialog: Dialog, turn_context: TurnContext, accessor:StatePropertyAccessor
    ):
        logging.info(f"Running dialog helper")
        dialog_set = DialogSet(accessor)
        dialog_set.add(dialog)

        dialog_context:DialogContext = await dialog_set.create_context(turn_context)
        results = await dialog_context.continue_dialog()
        if results.status == DialogTurnStatus.Empty:
            # Check if there is an active dialog to continue
            logging.info("No active dialog. Starting a dialog: Dialogs available: {}".format(dialog_context.dialogs))
            logging.info(f"Starting a new dialog...{dialog.id}")
            await dialog_context.begin_dialog(dialog.id)
        
