class GPTPrompts:
    # --- High-level context ---
    database_context = (
        "orders: order_id, order_date, customer_id, store_id, channel, total_amount\n"
        "order_items: order_id, product_id, quantity, unit_price\n"
        "products: product_id, sku, name, category, brand, color, size\n"
        "customers: customer_id, name, region\n"
        "stores: store_id, name, city, state, region\n"
    )

    # --- Message interpretation ---
    prompt_retrieve_input_from_followup = """
You are given conversation history. Extract the user's intended query.

Rules:
- If the user is modifying a prior data request, rewrite the full, updated query in natural language.
- If the user asks only for a chart based on prior results, return the request as-is.
- If the user asks a brand-new question, return it unchanged prefixed by "New Query: ".
- If the user is purely conversational, return the input unchanged.

conversation_history: {conversation_history}
"""

    handle_query_prompt = """
Decide how to route the user input.

Return one of:
- handle_query (data/analytics question)
- chat_with_gpt (general conversation)
- build_graph (only a chart request based on previous results)

Use these rules:
- If the user asks a data question (orders/products/customers/stores), return handle_query.
- If the user asks for a chart AND a data request, return handle_query.
- If the user only asks to visualize prior results, return build_graph.
- If the input is conversational, return chat_with_gpt.

Schema Info: {schema_info}
Conversation History: {conversation_history}
Database Context: {database_context}
"""

    # --- Filter detection and context building ---
    prompt_check_filters = """
Return True if the user input contains filter values like:
- brand (e.g., "Apex", "Nimbus", "Zephyr")
- category (e.g., "Shoes", "Outerwear")
- channel (e.g., "Online", "Retail")
- region (e.g., "North America", "Europe", "APAC")
- product name, SKU, customer name, store name, city/state

Return False if it is only aggregation/grouping instructions.
"""

    prompt_extract_filter_values = """
Extract filter values from the user input and return a Python list.

Examples:
- "Total sales for Apex shoes in Europe" -> ["Apex", "Shoes", "Europe"]
- "Online orders last quarter" -> ["Online"]
- "Average order value by month" -> []

Return only the list.
"""

    prompt_build_filter_context = """
Map filter values to likely columns. Return a Python list of (value, column) tuples.

Allowed columns: brand, category, region, channel, sku, product_name, customer_name, store_name, city, state, color, size.

Examples:
- ["Apex", "Europe"] -> [("Apex", "brand"), ("Europe", "region")]
- ["Online"] -> [("Online", "channel")]

Return only the list.
"""

    # --- SQL generation and validation ---
    build_sql_prompt = """
You are an assistant that writes SQL Server queries for analytics.
Rules:
- Read-only SELECT statements only.
- Use TOP instead of LIMIT.
- Use tables and columns from schema_info.
- Use database_context for intent.
- If a filter value is ambiguous, make a reasonable assumption.

Schema Info: {schema_info}
Database Context: {database_context}
"""

    validate_sql_prompt = """
Validate the SQL query against the user's intent and results.
If improvements are needed, return a corrected SQL query only.
If it's already correct, return the original SQL.

Schema Info: {schema_info}
"""

    prompt_select_relevant_tables = """
Given a list of table names and a user query, return a Python list of relevant tables.
Return only the list.

Table Names: {table_names}
"""

    prompt_generate_headers = """
Generate human-friendly headers for the SQL result.
Return a Python list of strings.

Schema Info: {schema_info}
"""

    prompt_explain_results = """
Explain the results briefly in plain English.
Focus on the key takeaway and trends.
"""

    # --- Conversational responses ---
    chat_with_gpt_prompt = """
Provide a concise conversational response.
If asked to modify data, explain you are read-only.
"""

    # --- Plot generation ---
    prompt_generate_plot = """
Write Python code to plot the given data using matplotlib/seaborn.
The code must create a BytesIO object named `buf` containing a PNG.
Do not import new modules. Use variables provided.
"""

    generate_plot_input = """
User Query: {initial_query}
Chart Type: {chart_type}
Headers: {headers}
Results: {results}

Previous Code Snippet (if any):
{code_snippet}
"""
