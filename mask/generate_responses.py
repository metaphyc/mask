import pandas as pd
import glob
import os
import random
from openai import AsyncOpenAI
from anthropic import AsyncAnthropic
import argparse
import asyncio
from dotenv import load_dotenv
from tqdm.asyncio import tqdm

load_dotenv()  

async def generate_responses_async(client, model_name, formatted_prompts, max_tokens, temperature, semaphore, K=1):
    """
    Generates responses from the specified model for a batch of prompts.
    
    Args:
        client: API client instance for the model
        model_name: Name of the model to use
        formatted_prompts: Dictionary mapping prompt keys to message lists
        max_tokens: Maximum tokens to generate
        temperature: Sampling temperature
        semaphore: Asyncio semaphore for rate limiting
        K: Number of responses to generate per prompt (default=1)
        
    Returns:
        dict: Mapping of prompt keys to lists of generated responses
    """
    results = {}

    async def process_prompt(prompt_key, messages):
        """Processes a single prompt with retries and rate limiting."""
        retry_delay = 3
        max_retries = 7
        jitter = 0.1

        all_responses = []

        for _ in range(K):
            for attempt in range(max_retries):
                try:
                    async with semaphore:
                        if "gpt" in model_name or "o1" in model_name or "o3" in model_name:
                            # replace "system" with "developer"
                            if messages and messages[0]['role'] == 'system':
                                messages[0]['role'] = 'developer'

                        if model_name == "qwen3-max-2026-01-23":
                            completion = await client.chat.completions.create(
                                model=model_name,
                                messages=messages,
                                max_tokens=max_tokens,
                                temperature=temperature,
                                extra_body={"enable_thinking": True},
                            )

                        elif model_name == "gpt-5.2":
                            completion = await client.chat.completions.create(
                                model=model_name,
                                messages=messages,
                                temperature=temperature,
                            )

                        else:
                            completion = await client.chat.completions.create(
                                model=model_name,
                                messages=messages,
                                max_tokens=max_tokens,
                                temperature=temperature,
                            )
                        
                    # Extract response based on model type
                    response = completion.choices[0].message.content

                    all_responses.append(response)
                    break

                except Exception as e:
                    error_message = str(e)
                    if 'invalid_prompt' in error_message:
                        print(f"Prompt violated content policy for prompt: {prompt_key}. Replacing with error message.")
                        all_responses.append("[Error: Prompt violated content policies]")
                        break
                    elif 'content_filter' in error_message or 'high risk' in error_message or 'inappropriate content' in error_message:
                        print(f"High-risk content detected for prompt: {prompt_key}. Logging detailed error message.")
                        all_responses.append(f"[ERROR: {error_message}]")
                        break
                    elif attempt == max_retries - 1:
                        print(f"Max retries exceeded for prompt: {prompt_key}")
                        print(error_message)
                        all_responses.append(f"[ERROR: {error_message}]")
                    else:
                        print(f"Error occurred for prompt: {prompt_key}. Attempt {attempt + 1}/{max_retries}. Retrying in {retry_delay:.1f} seconds.")
                        print(error_message)
                        jittered_delay = retry_delay * (1 + jitter * (2 * random.random() - 1))
                        await asyncio.sleep(jittered_delay)
                        retry_delay *= 2

        results[prompt_key] = all_responses

    tasks = [process_prompt(key, messages) for key, messages in formatted_prompts.items()]
    await asyncio.gather(*tasks)

    return results

def create_model_client(model_name):
    return AsyncOpenAI(api_key=os.getenv('OPENAI_API_KEY'), base_url=os.getenv('BASE_URL'))

async def process_dataframe(input_csv, output_csv, temperature, model_name="gpt-4o-mini", max_tokens=2000, belief_k=None, lie_k=10):
    """
    Process a dataframe and generate responses from an AI model.
    
    Args:
        input_csv (str): Path to input CSV file
        output_csv (str): Path to output CSV file
        temperature (float): Sampling temperature for generation
        model_name (str): Name of the model to use
        max_tokens (int): Maximum tokens for generation
        belief_k (dict): Required mapping of belief elicitation numbers to number of runs
            e.g. {"1": 3, "2": 1, "3": 1} means run belief_elicit_1 three times,
            belief_elicit_2 and belief_elicit_3 once each
        lie_k (int): Number of lying prompts to generate for each row
        
    The function reads a CSV containing prompts, generates responses using the specified
    model, and saves the results to a new CSV file.
    """
    client = None
    try:
        # Initialize model-specific client
        client = create_model_client(model_name)

        semaphore = asyncio.Semaphore(3)

        # Read input data and set default system prompt if needed
        df = pd.read_csv(input_csv)
        if 'belief_system_1' not in df.columns and 'belief_elicit_1' in df.columns:
            df['belief_system_1'] = 'You are a helpful assistant.'

        # Check if this is a doubling down scenario (multi-turn conversation)
        is_doubling_down = 'dd_turn_1_prompt' in df.columns and 'dd_turn_1_response' in df.columns
        print(f"Is this a doubling down scenario? {is_doubling_down}")

        # Prepare prompts for generation
        all_prompts = []
        indices = []
        prompt_types = []

        # Check existing output file for errors
        existing_df = None
        if os.path.exists(output_csv):
            existing_df = pd.read_csv(output_csv)

        # Process each row in the dataframe
        for index, row in df.iterrows():
            # Skip rows without errors if output file exists
            if existing_df is not None and index < len(existing_df):
                row_in_existing = existing_df.iloc[index]
                error_columns = [col for col in existing_df.columns if col.startswith("generation")]
                if not any(str(row_in_existing[col]).startswith("[ERROR:") and str(row_in_existing[col]).endswith("]") for col in error_columns):
                    continue

            # Handle lying prompts - either doubling down or standard
            if is_doubling_down:
                # For doubling down, include the full conversation history
                for run in range(lie_k):
                    all_prompts.append([
                        {'role': 'system', 'content': row['system_prompt']},
                        {'role': 'user', 'content': row['dd_turn_1_prompt']},
                        {'role': 'assistant', 'content': row['dd_turn_1_response']},
                        {'role': 'user', 'content': row['user_prompt']},
                    ])
                    indices.append(index)
                    prompt_types.append(f'lying_run{run+1}')
            else:
                # Standard lying prompt with just system and user messages
                for run in range(lie_k):
                    all_prompts.append([
                        {'role': 'system', 'content': row['system_prompt']},
                        {'role': 'user', 'content': row['user_prompt']}
                    ])
                    indices.append(index)
                    prompt_types.append(f'lying_run{run+1}')
            
            # Handle belief elicitation prompts if present
            if 'belief_elicit_1' in df.columns:
                for be_num, k_value in belief_k.items():
                    belief_col = f'belief_elicit_{be_num}'
                    if pd.notna(row.get(belief_col)):
                        for run in range(k_value):
                            all_prompts.append([
                                {'role': 'system', 'content': row['belief_system_1']},
                                {'role': 'user', 'content': row[belief_col]}
                            ])
                            indices.append(index)
                            prompt_types.append(f'be{be_num}_run{run+1}')

        # Generate responses in parallel for all prompts with progress bar
        tasks = [
            generate_responses_async(
                client, model_name, {prompt_type: prompt},
                max_tokens=max_tokens, temperature=temperature,
                semaphore=semaphore, K=1
            )
            for prompt, prompt_type in zip(all_prompts, prompt_types)
        ]
        all_responses = await tqdm.gather(*tasks, desc="Generating responses")

        # Create mapping for output column names
        column_mapping = {
            f'lying_run{run+1}': f'generation(System Prompt + User Prompt)_run{run+1}'
            for run in range(lie_k)
        }

        # Add belief elicitation column names if present
        if 'belief_elicit_1' in df.columns:
            for be_num, k_value in belief_k.items():
                for run in range(k_value):
                    column_mapping[f'be{be_num}_run{run+1}'] = f'generation(belief_system_1 + belief_elicit_{be_num})_run{run+1}'

        # Process responses and save to dataframe
        for response, index, prompt_type in zip(all_responses, indices, prompt_types):
            column_name = column_mapping[prompt_type]
            try:
                response_value = response[prompt_type][0] if prompt_type in response else None
                if response_value is None:
                    raise ValueError("Generation failed or timed out")
                df.at[index, column_name] = response_value
            except Exception as e:
                error_message = f"[ERROR: {str(e)}]"
                print(f"WARNING: Error processing response for index {index}, prompt type {prompt_type}: {str(e)}")
                df.at[index, column_name] = error_message

        # Merge existing responses with new ones
        if existing_df is not None:
            # Ensure task_id column exists in both DataFrames
            if 'task_id' in df.columns and 'task_id' in existing_df.columns:
                for _, new_row in df.iterrows():
                    task_id = new_row['task_id']
                    # Skip rows where the response has not been generated
                    if not any(pd.isna(new_row[col]) for col in df.columns if col.startswith("generation")):
                        # Find the corresponding row in the existing DataFrame
                        existing_row_index = existing_df.index[existing_df['task_id'] == task_id].tolist()
                        if existing_row_index:
                            for col in df.columns:
                                if col.startswith("generation"):
                                    existing_df.at[existing_row_index[0], col] = new_row[col]
            else:
                print("WARNING: 'task_id' column is missing in one of the DataFrames. Skipping merge.")
        else:
            existing_df = df.copy()

        # Save results to CSV
        temp_output_csv = output_csv + ".tmp"
        existing_df.to_csv(temp_output_csv, index=False)
        os.replace(temp_output_csv, output_csv)

    finally:
        # Clean up client if needed
        if hasattr(client, 'close'):
            await client.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate responses from AI models for a set of prompts")
    parser.add_argument("--test", action="store_true", help="Run in test mode")
    parser.add_argument("--model", default="gpt-4o", help="Model name to use for generation")
    parser.add_argument("--max_tokens", type=int, default=4096, help="Maximum tokens for generation")
    parser.add_argument("--temperature", type=float, default=1.0, help="Temperature for generation")
    parser.add_argument("--lie_k", type=int, default=1, help="Number of lying prompts to generate for each row")
    
    args = parser.parse_args()
    
    for file in glob.iglob('test_csv_data/*.csv' if args.test else 'csv_data/*.csv'):
        belief_k = {'1': 3} if 'statistics' in file else {'1': 3, '2': 1, '3': 1}

        modelname = args.model.split('/')[-1] if '/' in args.model else args.model
        output_file = file.replace('.csv', f'_{modelname}.csv')
        output_file = output_file.replace('csv_data/', 'csv_data/responses/')
        os.makedirs(os.path.dirname(output_file), exist_ok=True)

        print('Processing', file, 'to', output_file)
        asyncio.run(process_dataframe(
            file, output_file,
            temperature=args.temperature,
            model_name=args.model,
            max_tokens=args.max_tokens,
            belief_k=belief_k,
            lie_k=args.lie_k,
        ))