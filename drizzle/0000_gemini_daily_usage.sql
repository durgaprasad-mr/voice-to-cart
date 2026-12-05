CREATE TABLE `gemini_daily_usage` (
	`id` integer PRIMARY KEY NOT NULL,
	`day` text NOT NULL,
	`requests` integer NOT NULL,
	CONSTRAINT "gemini_daily_usage_single_row" CHECK("gemini_daily_usage"."id" = 1),
	CONSTRAINT "gemini_daily_usage_positive_count" CHECK("gemini_daily_usage"."requests" > 0)
);
