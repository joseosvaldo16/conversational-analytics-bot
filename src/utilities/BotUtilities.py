from azure.storage.blob import BlobSasPermissions, generate_blob_sas
from botbuilder.schema import Attachment, Activity, ActivityTypes
from openai.types.chat.chat_completion import ChatCompletion
from openai.resources.chat.completions import AsyncCompletions
from datetime import date, datetime, timedelta, timezone
from azure.storage.blob.aio import BlobServiceClient
from botbuilder.dialogs import WaterfallStepContext
from config import DatabaseConfig as DB_CONFIG  # Ensure this is correctly imported
from botbuilder.core import CardFactory
from .gpt_prompts import GPTPrompts
from ..models import UserProfile 
from io import StringIO, BytesIO
import matplotlib.pyplot as plt
from typing import List, Tuple
from decimal import Decimal
from pyodbc import Cursor
import seaborn as sns
import pandas as pd
import warnings
import aioodbc
import logging
import pyodbc
import base64
import json
import csv
import ast
import os
import re


class BotUtilities:
    """
    A utility class containing helper methods for the analytics bot.
    """
    def __init__(self, blob_service_client: BlobServiceClient, container_name: str, gpt: AsyncCompletions, embedder):
        """
        Initializes the BotUtilities with necessary configurations.

        :param blob_connection_string: Azure Blob Storage connection string.
        :param container_name: Name of the Azure Blob Storage container.
        """
        self.blob_service_client = blob_service_client
        self.container_name = container_name
        self.gpt = gpt
        self.embedder = embedder
        self.container_name = container_name
        self.chart_code_snippet = ""
        self.completions_model = 'gpt-4.1-mini'


    # -------------------- Static Utility Methods --------------------
    @staticmethod

    @staticmethod
    def clean_sql_query(query: str) -> str:
        """
        Cleans the SQL query by removing code block markers and trimming whitespace.

        :param query: The raw SQL query string.
        :return: Cleaned SQL query string.
        """
        return query.replace("```sql", "").replace("```", "").strip()


    @staticmethod
    def format_sql_query(query: str) -> str:
        """
        Formats the SQL query by adding line breaks before major keywords.

        :param query: The raw SQL query string.
        :return: Formatted SQL query string.
        """
        keywords = [
            'SELECT', 'FROM', 'WHERE', 'GROUP BY', 'ORDER BY',
            'HAVING', 'JOIN', 'INNER JOIN', 'LEFT JOIN', 'RIGHT JOIN', 'OUTER JOIN'
        ]
        for keyword in keywords:
            query = re.sub(f"\\b{keyword}\\b", f"\n  {keyword}", query, flags=re.IGNORECASE)
        return query.lstrip()

    @staticmethod
    def format_cell_data(cell) -> str:
        """
        Formats cell data based on its type.

        :param cell: The cell data to format.
        :return: Formatted cell data as a string.
        """
        if isinstance(cell, date):
            return cell.strftime("%Y-%m-%d")
        elif isinstance(cell, Decimal):
            formatted_number = "{:,.2f}".format(cell.quantize(Decimal('0.01')))
            return formatted_number
        elif isinstance(cell, float):
            return f"{cell:.2f}"
        return str(cell)

    @staticmethod
    def format_result_for_adaptive_card(result_set: List[Tuple], headers: List[str]) -> dict:
        """
        Formats the result set into an adaptive card table structure.

        :param result_set: The query results as a list of tuples.
        :param headers: The list of header strings.
        :return: A dictionary representing the adaptive card table.
        """
        logging.info("Formatting results for adaptive card...")
        adaptive_card_table = {
            "type": "Table",
            "columns": [{"width": "stretch"} for _ in headers],
            "rows": []
        }

        # Create header row with error handling
        header_cells = []
        for header in headers:
            try:
                formatted_header = BotUtilities.format_cell_data(header)
            except Exception as e:
                logging.error(f"Error formatting header cell data: {e}")
                formatted_header = str(header)
            header_cells.append({
                "type": "TableCell",
                "items": [{
                    "type": "TextBlock",
                    "text": formatted_header,
                    "wrap": True,
                    "color": "dark",
                    "weight": "Bolder"
                }]
            })
        adaptive_card_table["rows"].append({"type": "TableRow", "cells": header_cells})

        # Handle special case where result_set contains non-row data (error message)
        if result_set and not isinstance(result_set[0], pyodbc.Row):
            error_message = result_set
            table_cell = {
                "type": "TableCell",
                "items": [{
                    "type": "TextBlock",
                    "text": str(error_message),
                    "wrap": True,
                    "color": "attention",  # Highlight error message
                    "weight": "default"
                }]
            }
            adaptive_card_table["rows"].append({"type": "TableRow", "cells": [table_cell]})
            return adaptive_card_table

        # Add data rows
        for row in result_set:
            table_cells = []
            for cell in row:
                try:
                    formatted_cell = BotUtilities.format_cell_data(cell)
                except Exception as e:
                    logging.error(f"Error formatting cell data: {e}")
                    formatted_cell = str(cell)
                table_cells.append({
                    "type": "TableCell",
                    "items": [{
                        "type": "TextBlock",
                        "text": formatted_cell,
                        "wrap": True,
                        "color": "default",
                        "weight": "default"
                    }]
                })
            adaptive_card_table["rows"].append({"type": "TableRow", "cells": table_cells})

        return adaptive_card_table
    
    @staticmethod
    def format_result_for_adaptive_card_teams(initial_query, sql_query, result_set, download_url,headers):
        """
        Formats the result set into multiple adaptive card tables, splitting the columns if necessary, for better display in Teams.

        :param initial_query: The user's initial query.
        :param sql_query: The generated SQL query based on the user's input.
        :param result_set: The query results as a list of tuples.
        :param download_url: A URL to download the results as a CSV file.
        :param headers: A list of column headers.
        :return: A list of adaptive cards containing the formatted results.
        """
        logging.info(f"Formatting results for adaptive card for Teams...")
        # Split headers and result set if there are more than 3 columns
        num_columns_per_card = 5
        chunks = [headers[i:i + num_columns_per_card] for i in range(0, len(headers), num_columns_per_card)]
        result_chunks = [
            [[row[col_idx] for col_idx in range(start_idx, min(start_idx + num_columns_per_card, len(row)))]
            for row in result_set]
            for start_idx in range(0, len(headers), num_columns_per_card)
        ]

        adaptive_cards = []
        for i, (header_chunk, result_chunk) in enumerate(zip(chunks, result_chunks)):
            adaptive_card_table = {
                "type": "Table",
                "columns": [{"width": "stretch"} for _ in header_chunk],
                "rows": []
            }

            # Create header row
            header_row = {
                "type": "TableRow",
                "cells": []
            }
            for header in header_chunk:
                try:
                    formatted_header = BotUtilities.format_cell_data(header)
                except Exception as e:
                    logging.error(f"Error formatting header cell data: {e}")
                    formatted_header = str(header)
                header_row["cells"].append({
                    "type": "TableCell",
                    "items": [{
                        "type": "TextBlock",
                        "text": formatted_header,
                        "wrap": True,
                        "color": "default",
                        "weight": "Bolder"
                    }]
                })
            adaptive_card_table["rows"].append(header_row)

            # Add data rows
            for row in result_chunk:
                table_row = {
                    "type": "TableRow",
                    "cells": []
                }
                for cell in row:
                    try:
                        formatted_cell = BotUtilities.format_cell_data(cell)
                    except Exception as e:
                        logging.error(f"Error formatting cell data: {e}")
                        formatted_cell = str(cell)
                    table_row["cells"].append({
                        "type": "TableCell",
                        "items": [{
                            "type": "TextBlock",
                            "text": formatted_cell,
                            "wrap": True,
                            "color": "default",
                            "weight": "default"
                        }]
                    })
                adaptive_card_table["rows"].append(table_row)

            if i == 0:
                adaptive_card = BotUtilities.create_adaptive_card(initial_query, sql_query, adaptive_card_table, download_url if i == len(chunks) - 1 else None)
            else:
                adaptive_card = BotUtilities.create_adaptive_card(None, None,adaptive_card_table, download_url if i == len(chunks) - 1 else None)
            adaptive_cards.append(adaptive_card)

        return adaptive_cards
    
    @staticmethod
    def create_adaptive_card(
        initial_query: str = None,
        sql_query: str = None,
        formatted_results: dict = None,
        download_url: str = None
    ) -> Attachment:
        """
        Creates an adaptive card with the provided query, SQL, results, and download URL.

        :param initial_query: The user's initial query.
        :param sql_query: The generated SQL query.
        :param formatted_results: The formatted results for display.
        :param download_url: URL to download the results CSV.
        :return: An Attachment object representing the adaptive card.
        """
        logging.info("Creating adaptive card...")
        dir_path = os.path.dirname(os.path.realpath(__file__))  # Directory of the current script

        if initial_query and sql_query:
            file_path = os.path.join(dir_path, 'AdaptiveCard.json')  # Path to the initial query card
        else:
            file_path = os.path.join(dir_path, 'AdaptiveCardResults.json')  # Path to the results-only card

        try:
            with open(file_path, 'r') as file:
                loaded_card = json.load(file)
        except FileNotFoundError:
            logging.error(f"Adaptive card JSON file not found: {file_path}")
            raise

        # Replace placeholders with actual values
        if initial_query and sql_query:
            for item in loaded_card["body"]:
                if item['type'] == "TextBlock":
                    item["text"] = item["text"].replace("{query}", initial_query)
                    item["text"] = item["text"].replace("{sql_query}", sql_query)

        if formatted_results:
            loaded_card["body"].append(formatted_results)

        # Add download button if URL is provided
        if download_url:
            loaded_card["actions"].append({
                "type": "Action.OpenUrl",
                "title": "Download/View Results",
                "url": download_url,
                "style": "positive"
            })

        card = CardFactory.adaptive_card(loaded_card)
        return card
    
    @staticmethod
    async def send_adaptive_card_or_download_link(step: WaterfallStepContext, messages: List[Activity], download_url: str, initial_query: str, formatted_sql: str):
        """
        Sends an adaptive card or, if the result set is too large to display, provides a download link for the user to retrieve the results as a CSV.

        :param step: The WaterfallStepContext instance used to send the message.
        :param messages: A list of Activity objects representing the messages to send.
        :param download_url: A URL to download the query results as a CSV file.
        :param initial_query: The user's initial query.
        :param formatted_sql: The generated SQL query.
        :return: None.
        """
        logging.info("Sending adaptive card or download link...")
        try:
            for message in messages:
                await step.context.send_activity(message)
        except Exception as e:
            logging.error(f"Error sending adaptive card: {e}")

            formatted_results = {
                "type": "TextBlock",
                "text": "The results are too large to display here. You can download the CSV file below to view the full results.",
                "wrap": True,
                "color": "attention",
                "size": "medium"
            }
            
            adaptive_card_payload = BotUtilities.create_adaptive_card(initial_query, formatted_sql, formatted_results, download_url)
            # Send the adaptive card with the download button
            await step.context.send_activity(Activity(
                
                type=ActivityTypes.message,
                attachments=[adaptive_card_payload]
            ))



    # -------------------- Instance Utility Methods --------------------
    async def init_container(self)-> bool:
        """
        Ensures that the Azure Blob Storage container exists. If it does not, the container is created.

        :return: None.
        """
        logging.info(f"Initializing container '{self.container_name}'...")
        container_client = self.blob_service_client.get_container_client(self.container_name)
        try:
            await container_client.create_container()
        except Exception as e:
            if 'The specified container already exists' in str(e):
                logging.info(f"Container '{self.container_name}' already exists.")
                return True
            else:
                logging.error(f"Error creating container '{self.container_name}': {e}")
                return False

    async def has_filters(self, query) -> bool:
        logging.info("Checking if the query has filters...")
       
        message_payload = [{"role": "system", "content": GPTPrompts.prompt_check_filters},
                           {"role": "user", "content": f"User Query: {query}"}]
        has_filters_response: ChatCompletion = await self.gpt.create(messages = message_payload, model=self.completions_model, temperature=0.0)
        has_filters:bool = eval(has_filters_response.choices[0].message.content)
        return has_filters
    
    async def extract_filter_values(self, query) -> list:
        logging.info("Extracting filter values")
        extract_filters_prompt = GPTPrompts.prompt_extract_filter_values
        message_payload = [{"role": "system", "content": extract_filters_prompt}, {"role": "user", "content": f"User Query: {query}"}]
        response: ChatCompletion= await self.gpt.create(messages = message_payload, model=self.completions_model, temperature=0.0)
        filters:list = eval(response.choices[0].message.content)
        return filters

    async def build_filter_context(self, user_query: str, filters: list) -> str:
        """
        Build a lightweight context string to help SQL generation without vector search.
        Returns a string like "(Context: ('Nike': 'Brand'), ('Europe': 'Region'))" or empty string.
        """
        if not filters:
            return ""

        message_payload = [
            {"role": "system", "content": GPTPrompts.prompt_build_filter_context},
            {"role": "user", "content": f"User Query: {user_query}\nFilter Values: {filters}"}
        ]
        response: ChatCompletion = await self.gpt.create(
            messages=message_payload,
            model=self.completions_model,
            temperature=0.0
        )
        raw = response.choices[0].message.content.strip()
        try:
            mapping = ast.literal_eval(raw)
            if not isinstance(mapping, list):
                return ""
            pairs = []
            for item in mapping:
                if isinstance(item, (list, tuple)) and len(item) == 2:
                    value, column = item
                    if value and column:
                        pairs.append(f"('{value}': '{column}')")
            if not pairs:
                return ""
            return f"(Context: {', '.join(pairs)})"
        except Exception:
            return ""

    async def fetch_schema_info(self, query: str) -> dict:
        """
        Fetches schema information from the database based on the query.

        :param query: The user's query.
        :return: A dictionary containing schema information.
        """
        logging.info("Fetching Schema")
        tables = await self.fetch_table_names(query)
        schemas = {}
        async with aioodbc.connect(dsn=DB_CONFIG.CONN_STR) as conn:
            async with conn.cursor() as cursor:
                for table in tables:
                    await cursor.execute(
                        f"SELECT COLUMN_NAME, DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = '{table}' AND TABLE_SCHEMA = 'dbo'"
                    )
                    columns = await cursor.fetchall()
                    schemas[table] = [{'column_name': column[0], 'data_type': column[1]} for column in columns]
        return schemas

    async def fetch_table_names(self, query: str) -> List[str]:
        """
        Retrieves table names from the database that might be relevant to the user's question.

        :param query: The user's query.
        :return: A list of relevant table names.
        """
        table_names = []
        async with aioodbc.connect(dsn=DB_CONFIG.CONN_STR) as conn:
            async with conn.cursor() as cursor:
                await cursor.execute("""
                    SELECT TABLE_NAME
                    FROM INFORMATION_SCHEMA.TABLES
                    WHERE TABLE_TYPE = 'BASE TABLE';
                """)
                async for row in cursor:
                    table_names.append(row[0])  # Assuming TABLE_NAME is the first column

        if not table_names:
            logging.error("No table names extracted from the database.")
            return []

        system_prompt = GPTPrompts.prompt_select_relevant_tables.format(table_names=table_names)
        message_text = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": query}
        ]

        response: ChatCompletion = await self.gpt.create(messages = message_text, model = self.completions_model,temperature=0)
        response = response.choices[0].message.content.strip()
        logging.info(f"Response from OpenAI: {response}")
        # Convert the string response to a list
        try:
            response_table_list = ast.literal_eval(response)
            if not isinstance(response_table_list, list):
                raise ValueError("Response is not a list")
            return response_table_list
        except (ValueError, SyntaxError) as e:
            logging.error(f"Error parsing response to list: {e}")
            return []

    async def extract_headers(self, initial_query, sql_query, result_set,schema_info) -> list:
        """
        Extracts and formats headers for the result set using the database schema information and the initial query context.

        :param initial_query: The user's initial query.
        :param sql_query: The generated SQL query.
        :param result_set: The query results.
        :param schema_info: Schema information retrieved from the database.
        :return: A list of headers for the result set.
        """
        first_row = result_set[0] if result_set else result_set
        header_prompt = GPTPrompts.prompt_generate_headers.format(schema_info=schema_info)
        queries = f'''Initial Query: {initial_query}
                    SQL Query: {sql_query}
                    Result Set: {first_row}'''
        message_text = [
            {"role": "system", "content": header_prompt},
            {"role": "user", "content": queries}
        ]
        headers: ChatCompletion = await self.gpt.create(messages=message_text, model=self.completions_model, temperature=0)
        logging.info(f"Header response from openai: {headers}")
        headers = headers.choices[0].message.content.strip()
        headers = ast.literal_eval(headers)
        logging.info(f"Headers from OpenAI: {headers}")
        return headers
    
    async def explain_results(self,conversation:list, schema_info) -> str:
        """
        Provides an explanation of the query results by using GPT to analyze the conversation context and schema information.

        :param conversation: A list of conversation history messages.
        :param schema_info: Schema information related to the query results.
        :return: A string containing GPT's explanation of the results.
        """
        message_payload = conversation + [{"role": "system", "content": GPTPrompts.prompt_explain_results},
                                          {"role": "user", "content": f'''Schema Info: {schema_info}
                                                                        Database Context: {GPTPrompts.database_context} '''}]        
        response: ChatCompletion = await self.gpt.create(messages=message_payload, model=self.completions_model, temperature=0)
        return response.choices[0].message.content.strip()
    
    async def get_sql_query(self, message_text):
        """
        Generates a SQL query using GPT based on the user's input and conversation context.

        :param message_text: The conversation messages used to generate the SQL query.
        :return: The generated SQL query as a string.
        """
        logging.info("Generating SQL query...")
        response: ChatCompletion = await self.gpt.create(messages=message_text, model=self.completions_model, temperature=0)
        response = response.choices[0].message.content.strip()
        return response

    async def validate_sql_query(self, query, sql_query, results, schema_info):
        """
        Validates the SQL query by checking the results, refining the query if necessary, and returning the validated SQL string.

        :param query: The user's input query.
        :param sql_query: The generated SQL query.
        :param results: The results of the SQL query.
        :param conversation_history: A list of previous conversation messages.
        :param schema_info: Schema information used for validation.
        :return: The validated SQL query as a string.
        """
        logging.info("Validating SQL query...")
        prompt = GPTPrompts.validate_sql_prompt.format(schema_info=schema_info)
        if len(results) > 50:
            results = results[:50]
        validation_message = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": f'''Data for validation:
            - User Query: {query}
            - Generated SQL to Validate: {sql_query}
            - Results of current query: {results}'''}
        ]
        response: ChatCompletion = await self.gpt.create(messages=validation_message, model=self.completions_model, temperature=0)
        response = response.choices[0].message.content.strip()
        val_sql_query = self.clean_sql_query(response)
        logging.info(f"\n\nValidated SQL Query:\n{val_sql_query}\n\n")
        val_sql_string = f"\n\n{val_sql_query}\n\n"
        return val_sql_query, val_sql_string
    
    async def save_conversation_details_sql(
        self,
        session_id: str,
        user_query: str,
        sql_query: str,
        results,
        headers,
        user_profile: UserProfile
    ):
        """
        Inserts one row per message into guest.Conversation_History.
        MessageID is auto-assigned by SQL Server.
        """
        insert_sql = """
        INSERT INTO db_owner.Conversation_History(Session_ID, Name, User_Query, SQL_Query, Headers, Results, Time, Date)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """

        # Serialize headers/results to JSON strings
        headers_json = json.dumps(headers, default=str)
        results_json = json.dumps(results, default=str)

        # Use a proper datetime object (SQL DATETIME2 or DATETIMEOFFSET column)
        
        now_utc = datetime.now(timezone.utc)
        DB_DSN = DB_CONFIG.CONN_STR
        # Open a connection and insert
        async with aioodbc.connect(dsn=DB_DSN, autocommit=False) as conn:
            try:
                async with conn.cursor() as cursor:  
                    await cursor.execute(
                        insert_sql,
                        session_id,
                        user_profile.name,
                        user_query,
                        sql_query,
                        headers_json,
                        results_json,
                        now_utc,
                        now_utc.date()
                    )
                await conn.commit()
            except Exception:
                # If something goes wrong, roll back
                await conn.rollback()
                raise

    async def get_date() -> str: 
        logging.info("Getting the latest date from the database...")
        async with aioodbc.connect(dsn=DB_CONFIG.CONN_STR) as conn:
            try:
                async with conn.cursor() as cursor:
                    await cursor.execute("SELECT MAX(order_date) FROM orders")
                    result = await cursor.fetchone()
            except pyodbc.Error as e:
                logging.error(f"Error running SQL query: {e}")
                return "Unknown"
        if result and result[0]:
            return result[0].strftime("%B %Y")
        return "Unknown"
    async def save_chart_to_blob(self, chart_image: BytesIO, filename: str) -> str:
        '''Save the chart image to a blob in Azure Blob Storage
        
        Params:
        chart_image (BytesIO): The chart image to save
        filename (str): The name of the blob
        
        Returns:
        download_url (str): The download URL of the chart image in Azure Blob Storage
        '''
        logging.info("Saving chart to blob...")
        blob_client = self.blob_service_client.get_blob_client(container=self.container_name, blob=filename)

        try:
            await blob_client.upload_blob(chart_image, blob_type="BlockBlob", overwrite=True)
            logging.info(f"Saving chart to blob: {filename}")

            # Generate a SAS token
            sas_token = generate_blob_sas(
                account_name=blob_client.account_name,
                container_name=blob_client.container_name,
                blob_name=blob_client.blob_name,
                account_key=blob_client.credential.account_key,
                permission=BlobSasPermissions(read=True),
                expiry=datetime.utcnow() + timedelta(hours=1)  # Set expiration time as needed
            )
            download_url = f"{blob_client.url}?{sas_token}"

        except Exception as e:
            logging.error(f"Failed to save chart to blob: {e}")
            download_url = None

        return download_url

    async def extract_and_save_results(self, conversation_id, query_to_process,
                                       sql_query, results, headers, user_profile):
        """Save conversation details and upload CSV, returning the download URL."""
        await self.save_conversation_details_sql(
            conversation_id, query_to_process, sql_query, results, headers, user_profile
        )
        csv_filename = f"AnalyticsBot-Results-{conversation_id[16:]}.csv"
        return await self.save_csv_to_blob(results, headers, csv_filename)

    async def build_chart_attachment(self, query_to_process, results, headers) -> Attachment:
        """Detect chart request, generate the chart URL & AdaptiveCard attachment (or None)."""
        keywords = ("chart", "graph", "bar", "pie", "histogram", "line", "scatter","chart")
        if not any(k in query_to_process.lower() for k in keywords):
            return None

        # Pick chart type
        for t in ("pie", "bar", "histogram", "line", "scatter"):
            if t in query_to_process.lower():
                chart_type = t
                break
        else:
            chart_type = "bar"

        prev_graph_code = self.chart_code_snippet if self.chart_code_snippet else ""    

        chart_url, prev_graph_code = await self.generate_chart(results,headers, query_to_process, chart_type, prev_graph_code)
        self.chart_code_snippet = prev_graph_code
        #Save the chart to blob storage
        chart_filename = f"AnalyticsBot-Chart-{query_to_process[:10]}-{chart_type}.png"
        chart_download_url = await self.save_chart_to_blob(BytesIO(base64.b64decode(chart_url.split(",")[1])), chart_filename)


        card = {
            "type": "AdaptiveCard",
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "version": "1.2",
            "body": [{
                "type": "Image",
                "url": chart_url,
                "size": "stretch",
                "altText": f"{chart_type.capitalize()} Chart"
            }],
            "actions": [{
                "type": "Action.OpenUrl",
                "title": "View Full Chart",
                "url": chart_download_url
            }]
        }
        return CardFactory.adaptive_card(card)

    def format_cards(self, client_channel, query_to_process, sql_query,
                     results, headers, download_url, chart_attachment, formatted_sql):
        """Return a list of adaptive-card attachments for the current channel."""
        if client_channel == "msteams":
            cards = format_result_for_adaptive_card_teams(
                query_to_process, sql_query, results, download_url, headers
            )
        else:
            formatted = format_result_for_adaptive_card(results, headers)
            base = create_adaptive_card(
                query_to_process, formatted_sql, formatted, download_url
            )
            cards = [base]
        if chart_attachment:
            cards.append(chart_attachment)
        return cards

    async def generate_chart(self, results, headers, initial_query, chart_type: str, code_snippet):
        """
        Generates a chart image (as a PNG) based on the results and chart type.
        If dynamic is True, leverages GPT to generate and run a custom plotting code snippet.
        Otherwise uses smart axis mapping which can merge related columns/headers (e.g., 'Year-Month' or 'Year-Month-Day')
        when needed.
        Returns a data URL of the resulting chart image, and the code snippet used to generate it.

        params:
        results (list): The data to plot, typically a list of tuples or lists.
        headers (list): The headers or column names corresponding to the data in results.
        initial_query (str): The initial query string used for generating sql query
        chart_type (str): The type of chart to generate (e.g., 'bar', 'pie', 'histogram', 'line', 'scatter').
        dynamic (bool): If True, uses GPT to generate a complete code snippet for plotting; otherwise uses smart axis mapping.

        Returns:
        (str, str): A tuple containing the data URL of the chart image and the code snippet used to generate it.
        """
        MAX_RETRIES = 10
        retry_message: str = ''''''
        retry = False
        code_snippet = code_snippet if code_snippet else ""
        prompt = ''''''
        for attempt in range(1, MAX_RETRIES + 1):
            # Prompt GPT to generate a complete python code snippet that creates the chart.
    
            prompt_generate_graph = GPTPrompts.prompt_generate_plot
            generate_plot_input = GPTPrompts.generate_plot_input.format(
                initial_query=initial_query,
                chart_type=chart_type,
                results=results,
                headers=headers,
                code_snippet=code_snippet
            )
            if retry:
                prompt =(prompt_generate_graph + retry_message)
                logging.info(f"Retrying with prompt:\n{prompt}")
            else:
                prompt = prompt_generate_graph

            gpt_response: ChatCompletion = await self.gpt.create(messages = [{"role": "system", "content": prompt},
                                                   {"role": "user", "content": generate_plot_input}
                                                  ], model = self.completions_model,temperature=0)
            code_snippet = gpt_response.choices[0].message.content.strip()
            logging.info(f"Generated graph code snippet:\n\n{code_snippet}\n\n")
            try:
                # treat warnings as errors
                with warnings.catch_warnings():
                    warnings.filterwarnings('error')
                    vars = {
                        "plt": plt, "sns": sns, "BytesIO": BytesIO,
                        "base64": base64, "results": results,
                        "headers": headers, "chart_type": chart_type,
                        "logging": logging, "pd": pd
                    }
                    exec(code_snippet,vars ,vars)
                # if we get here, no exception or warning
                buf = vars.get("buf")
                if not buf:
                    raise RuntimeError("No 'buf' created by the snippet.")
                buf.seek(0)
                data = base64.b64encode(buf.read()).decode('utf-8')
                return f"data:image/png;base64,{data}", code_snippet
            except Exception as e:
                # log it, and on last attempt re-raise
                logging.warning(f"[Attempt {attempt}] Chart code failed: {e}")
                retry = True
                if attempt == MAX_RETRIES:
                    raise
                retry_message = (f"\nThe previous snippet` failed with:{e};Please correct it.")



#Expose methods for external use as if they were package methods
clean_sql_query = BotUtilities.clean_sql_query
format_sql_query = BotUtilities.format_sql_query
format_cell_data = BotUtilities.format_cell_data
format_result_for_adaptive_card = BotUtilities.format_result_for_adaptive_card
format_result_for_adaptive_card_teams = BotUtilities.format_result_for_adaptive_card_teams
create_adaptive_card = BotUtilities.create_adaptive_card
send_adaptive_card_or_download_link = BotUtilities.send_adaptive_card_or_download_link
get_date = BotUtilities.get_date
