"""Example 5

In this example we are going to configure our loggers the same way we did in Example 4, but we'll use code instead of
a config dict.

Example 4 used YAML and dictConfig to create JSONFormatter, attach it to a console handler, and give that handler
to the root logger. Example 5 does the same setup with Python objects. The app logger is still a singleton.

Example 4 notes, done in code
-----------------------------
In this example, we configure two loggers, the root logger and an app logger, and we write each log as JSON.

In our configuration we do the following:
1. Define JSONFormatter, a custom formatter that turns one LogRecord into one JSON line
2. Define a console handler, and attach that JSON formatter to it
3. Attach that handler to the root logger only, and set that logger to DEBUG level
4. Define the app logger, setting its level to INFO, with no handlers, but with propagation turned on (the default)

When we do this, info and error logs from app print as JSON. Each line includes time, logger name, level, message,
source file details, exception info, stack trace, and any extra fields passed with extra={...}.

YAML equivalent from Example 4:
    formatters:
      json:
        "()": __main__.JSONFormatter
    handlers:
      console:
        formatter: json
        class: logging.StreamHandler
        stream: ext://sys.stdout
    loggers:
      root:
        level: DEBUG
        handlers: [console]
      app:
        level: INFO

Example of this configuration:
    root_logger = logging.getLogger()
    app_logger = logging.getLogger("app")
    json_formatter = JSONFormatter()
    stream_handler.setFormatter(json_formatter)
    root_logger.addHandler(stream_handler)   # handler is on root only
    root_logger.setLevel(logging.DEBUG)
    app_logger.setLevel(logging.INFO)        # app has no handlers; propagate stays True

    logger.info("Message 1")
    logger.info("Message 2: val=%s", "value")
    logger.error("Message 3", extra={"a": 1, "b": 2, "c": 3})
"""

import inspect
import json
import logging
import sys
from datetime import UTC, datetime

logger = logging.getLogger("app")


def serialize_local_timestamp(t: float) -> str:
    # record.created is seconds since the epoch. Convert it to UTC and write an ISO-like string.
    dt = datetime.fromtimestamp(t, UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord):  # noqa: A003
        # Create a dictionary that gathers all the info we want to log.
        # Whatever we gather must be JSON serializable.
        #
        # Notes:
        # record.message is the raw (non-interpolated) message string. Use getMessage()
        #   so "Message 2: val=%s" becomes "Message 2: val=value".
        # record.created is a float. serialize_local_timestamp() turns that into UTC text.
        # formatException() and formatStack() turn exception and stack info into strings.

        log_dict = {
            "time": serialize_local_timestamp(record.created),
            "loggerName": record.name,
            "levelName": record.levelname,
            "levelNumber": record.levelno,
            "message": record.getMessage(),
            "module": record.module,
            "filename": record.filename,
            "filePath": record.pathname,
            "funcName": record.funcName,
            "exceptionInfo": (
                self.formatException(record.exc_info)
                if record.exc_info
                else None
            ),
            "stackTrace": (
                self.formatStack(record.stack_info)
                if record.stack_info
                else None
            ),
        }

        # Identify attributes that were passed in extras. Compare this record with a
        # plain LogRecord, then copy any extra keys such as a, b, and c from extra={...}.
        blank_record = logging.LogRecord("", 0, "", 0, "", (), None)
        standard_fields = {key for key, _ in inspect.getmembers(blank_record)}
        for key, value in inspect.getmembers(record):
            if key not in standard_fields:
                log_dict[key] = value

        return json.dumps(log_dict)


def configure_loggers():
    # Step 1: get the root logger.
    # logging.getLogger() with no name always returns the root logger.
    # YAML equivalent:
    #   loggers:
    #     root:
    #       level: DEBUG
    #       handlers: [console]
    root_logger = logging.getLogger()

    # Step 2: get the named logger "app".
    # This is the same singleton object that main() will get later with getLogger("app").
    # YAML equivalent:
    #   loggers:
    #     app:
    #       level: INFO
    app_logger = logging.getLogger("app")

    # Step 3: print this object's id so it can be compared with the id printed in main().
    # Same id means both calls returned the same logger object.
    print(f"app logger id: {hex(id(app_logger))}")

    # Step 4: create the custom JSON formatter.
    # Example 4 does the same with:
    #   formatters:
    #     json:
    #       "()": __main__.JSONFormatter
    # dictConfig uses that "()" key to construct JSONFormatter(). Here we construct it directly.
    json_formatter = JSONFormatter()

    # Step 5: create a console handler.
    # StreamHandler writes log text to a stream. sys.stdout is the console.
    # Example 4 does the same with:
    #   handlers:
    #     console:
    #       class: logging.StreamHandler
    #       stream: ext://sys.stdout
    stream_handler = logging.StreamHandler(stream=sys.stdout)

    # Step 6: attach the JSON formatter to the handler.
    # From now on, this handler prints each accepted record as one JSON line.
    # Example 4 YAML equivalent:
    #   handlers:
    #     console:
    #       formatter: json
    stream_handler.setFormatter(json_formatter)

    # Step 7: attach the handler to the root logger only.
    # app gets no handler of its own. Accepted app logs will propagate to root,
    # and root's console handler will print them.
    # Example 4 YAML equivalent:
    #   loggers:
    #     root:
    #       handlers: [console]
    root_logger.addHandler(stream_handler)

    # Step 8: set root to DEBUG.
    # Root will accept DEBUG and higher. The console handler has no extra level,
    # so anything that reaches root can be printed.
    # Example 4 YAML equivalent:
    #   loggers:
    #     root:
    #       level: DEBUG
    root_logger.setLevel(logging.DEBUG)

    # Step 9: set app to INFO.
    # app rejects DEBUG. INFO and higher are accepted, then propagate to root
    # because propagate defaults to True.
    # Example 4 YAML equivalent:
    #   loggers:
    #     app:
    #       level: INFO
    app_logger.setLevel(logging.INFO)


def main():
    # Step 10: print the id of the module-level "app" logger.
    # getLogger("app") at import time and getLogger("app") in configure_loggers()
    # return the same singleton. This id should match the id printed earlier.
    print(f"app logger id: {hex(id(logger))}")

    # Step 11: send the same sample messages as Example 4.
    # - Message 1 is a plain info log
    # - Message 2 interpolates val=%s through getMessage()
    # - Message 3 adds extra fields a, b, and c, which JSONFormatter copies onto the JSON object
    # - The exception log fills exceptionInfo and, because stack_info=True, stackTrace
    #
    # Sample JSON for Message 3:
    #   {"time": "...", "loggerName": "app", "levelName": "ERROR", "levelNumber": 40,
    #    "message": "Message 3", ..., "a": 1, "b": 2, "c": 3}
    logger.info("Message 1")
    logger.info("Message 2: val=%s", "value")
    logger.error("Message 3", extra={"a": 1, "b": 2, "c": 3})

    try:
        raise ValueError("This is a test exception")
    except ValueError:
        logger.exception("An exception occurred", stack_info=True)


if __name__ == "__main__":
    # Step 12: configure loggers first, then send the sample messages.
    # If main() ran first, app would have no handlers and no level settings yet.
    # Python would then fall back to lastResort, same idea as Example 1.
    configure_loggers()
    main()
