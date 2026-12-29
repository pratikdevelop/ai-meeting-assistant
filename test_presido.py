import os

from presidio_analyzer import AnalyzerEngine
from presidio_anonymizer import AnonymizerEngine, DeanonymizerEngine
from presidio_anonymizer.entities import OperatorConfig


def main() -> None:
    # Use a locally configured test key. Never commit encryption keys.
    crypto_key = os.getenv("PRESIDIO_CRYPTO_KEY")
    if not crypto_key:
        raise RuntimeError(
            "Set PRESIDIO_CRYPTO_KEY in your local .env before running this demo."
        )

    if len(crypto_key.encode("utf-8")) not in (16, 24, 32):
        raise ValueError(
            "PRESIDIO_CRYPTO_KEY must be 16, 24, or 32 bytes long."
        )

    analyzer = AnalyzerEngine()
    anonymizer = AnonymizerEngine()
    deanonymizer = DeanonymizerEngine()

    text_to_scrub = (
        "Hello, my name is John Doe and my phone number is 212-555-0199."
    )
    print(f"Original transcript:\n{text_to_scrub}\n")

    analysis_results = analyzer.analyze(
        text=text_to_scrub,
        language="en",
        entities=["PERSON", "PHONE_NUMBER", "EMAIL_ADDRESS"],
    )

    anonymized_result = anonymizer.anonymize(
        text=text_to_scrub,
        analyzer_results=analysis_results,
        operators={
            "DEFAULT": OperatorConfig(
                "encrypt",
                {"key": crypto_key},
            )
        },
    )
    print(f"Text for the LLM:\n{anonymized_result.text}\n")

    # Demonstration only: replace this line with a real LLM response
    # when integrating anonymization into the application pipeline.
    llm_response = f"Acknowledged. The user {anonymized_result.text}"

    restored_result = deanonymizer.deanonymize(
        text=llm_response,
        anonymizer_results=anonymized_result.items,
        operators={
            "DEFAULT": OperatorConfig(
                "decrypt",
                {"key": crypto_key},
            )
        },
    )
    print(f"Restored display text:\n{restored_result.text}")


if __name__ == "__main__":
    main()
