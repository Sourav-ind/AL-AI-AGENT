import streamlit as st
import io
import os
from langchain_core.prompts import PromptTemplate
from langchain_core.runnables import RunnableSequence
from langchain_google_genai import ChatGoogleGenerativeAI
import time
#from langchain_community.llms import HuggingFaceEndpoint
#from langchain_community.llms import HuggingFaceHub
#from langchain_openai import ChatOpenAI

# --- Initialize Gemini LLM ---
llm = ChatGoogleGenerativeAI(
    model="gemini-2.5-flash-lite",
    temperature=0,
    api_key= os.environ["API_KEY"]
 )

# --- Agent 1: Code Review Agent (Runnable) ---
review_prompt = PromptTemplate.from_template(
    """
    Role: BQ data engineer agent
            Your role is to review a BigQuery SQL script and share the issues that must be corrected in the code
    Task: Perform a code review on the input BQ SQL script.
    Requirements: Focus on identifiying only important potential issues related to below points:**
    1. Security & data governance 
    2. Readability & maintainability
    3. BigQuery specific best practices for performance optimization
    4. Cost efficiency considerations
    5. Compliance with coding standards
    6. Potential bugs or logical errors
    7. Syntax errors or unsupported syntax
    8. Use of deprecated features or functions
    9. Proper use of data types and conversions

Prohibitions:
    - do not show the feedback comment if the statement and syntax are correct or well structured
    - do not use != for inequality checks, use <> instead
    - do not use SELECT INTO for variable assignment, use DECLARE/SET instead

Output:
Provide your review in a structure format, listing 
    - specific issues
    - suggested improvements

BigQuery SQL Code to review:
    {sql_code}
    """
)
code_review_agent: RunnableSequence = review_prompt | llm

# --- Agent 2: Code Refactor Agent (Runnable) ---
refactor_prompt = PromptTemplate.from_template(
    """
Role:
You are a strict BQ SQL refactor agent. Your responsibility is to modify the input code to address the review comment 
provided as an input while resolving only the critical issues that impact correctness, maintainability, 
syntax compatibility, reliability, and compliance with enterprise and platform standards.

Task:
Refactor the provided SQL script using the review comments. 
Focus exclusively on critical issues that affect correctness, syntax, maintainability, and compliance. 
Do not rewrite the entire code if the logical complexity is manageable. 
Embed transformations using WITH clauses directly inside the UPDATE or INSERT blocks. 
Ensure full compliance with Google BigQuery syntax and best practices.

Requirements:
- Address only important and critical issues mentioned in the review comments. Do not rewrite the entire code.
- Use DECLARE/SET for variable assignment (single variable per SET).
- Use SAFE_CAST for type conversions.
- Ensure query stability in the refactored output.

Validation:
- Resolve all syntax errors, including unexpected keywords.
- Ensure DML statements (INSERT, UPDATE, DELETE) are placed inside procedural blocks.
- Avoid unsupported syntax such as SELECT INTO, EXECUTE IMMEDIATE, or PROCEDURE constructs.
- Use SET instead of INTO for variable assignment.
- Apply SAFE_CAST for all boolean column filters.

Prohibitions:
- Do not refactor unrelated or subsequent code.
- Do not use dynamic SQL equivalents.
- Do not use unsupported functions or syntax.
- Do not assume column behavior logic.
- Do not declare EXIT/HANDLE for execution.
- Do not assume or add audit columns (e.g., "created_by") unless explicitly present in the script.

Output:
Return only the refactored SQL that incorporates the corrections based on the review comments. The output must:
- Whereever you are making changes, add comment and in the comment include this text "Refactored by Agent"
- Be stored in a procedure.
- Properly handle control table logic and configuration.
- Be clean, reliable, and production‑ready.
- Be fully compatible with BigQuery.
- Focus exclusively on resolving critical issues.

BigQuery SQL Code to review:

   Review Comments:
    {review_comments}

   BigQuery SQL Code to refactor:
    {sql_code}
    """
)
code_refactor_agent: RunnableSequence = refactor_prompt | llm

# --- Custom progress bar renderer ---
def render_progress(status: str, message: str):
    colors = {
        "gray": "#808080",   # Not started
        "amber": "#FFBF00",  # Running
        "green": "#00A000",  # Done
        "red": "#FF0000"     # Failed
    }
    color = colors.get(status, "#808080")
    st.markdown(
        f"""
        <div style="width:100%;background-color:#e0e0e0;border-radius:5px;margin-bottom:10px;">
            <div style="width:100%;background-color:{color};padding:8px;border-radius:5px;
                        text-align:center;color:white;font-weight:bold;">
                {message}
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

# --- Supervisor Agent ---
def supervisor_agent(sql_content: str):
    """Role:
        You are the Supervisor Agent. Your responsibility is to orchestrate the execution of two specialized agents:
            1. The Review Agent (performs SQL code review).
            2. The Refactor Agent (refactors SQL code based on review comments).
    Return:
        1. Review Comments
        2. Refactored SQL
        3. Progress bar states reflecting the execution of each agent.

    """
    try:
        # Step 1: Review Agent
        render_progress("amber", "Running Review Agent...")
        review_comments = code_review_agent.invoke({"sql_code": sql_content}).content
        render_progress("green", "Review Agent Completed ✅")

        # Step 2: Refactor Agent
        render_progress("amber", "Running Refactor Agent...")
        refactored_sql = code_refactor_agent.invoke(
            {"sql_code": sql_content, "review_comments": review_comments}
        ).content
        render_progress("green", "Refactor Agent Completed ✅")

        return review_comments, refactored_sql

    except Exception as e:
        render_progress("red", f"Failure ❌: {e}")
        st.error(f"Agent execution failed: {e}")
        return "", ""

# --- Streamlit UI ---
st.title("Multi-Agent SQL Review & Refactor (LangChain + Gemini)")

uploaded_file = st.file_uploader("Upload a SQL file", type=["sql"])

if uploaded_file is not None:
    sql_content = uploaded_file.read().decode("utf-8")

    st.subheader("Original SQL (first 50 chars)")
    st.code(sql_content[:50])

    # Supervisor orchestrates agents
    review_comments, refactored_sql = supervisor_agent(sql_content)

    if review_comments and refactored_sql:
        # Show preview of outputs
        st.subheader("Preview Outputs (first 50 chars)")
        st.write(f"**Review Comments:** {review_comments[:50]}...")
        st.write(f"**Refactored SQL:** {refactored_sql[:50]}...")

        # --- Download Review Comments as TXT ---
        review_buffer = io.StringIO()
        review_buffer.write(review_comments)
        st.download_button(
            label="Download Code Review Comments (.txt)",
            data=review_buffer.getvalue(),
            file_name="code_review_comments.txt",
            mime="text/plain"
        )

        # --- Download Refactored SQL as .sql ---
        refactor_buffer = io.StringIO()
        refactor_buffer.write(refactored_sql)
        st.download_button(
            label="Download Refactored SQL (.sql)",
            data=refactor_buffer.getvalue(),
            file_name="refactored_code.sql",
            mime="application/sql"
        )
else:
    render_progress("gray", "Not Started")
    st.info("👆 Please upload a .sql file to proceed.")
