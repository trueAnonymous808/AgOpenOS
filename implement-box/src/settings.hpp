// The settings of the box, and how they are kept.
#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>

namespace box
{
	enum class Field : std::size_t
	{
#define FIELD(name, least, most, first) name,
#include "settings.def"
#undef FIELD
		Count
	};

	constexpr std::size_t FIELDS = static_cast<std::size_t>(Field::Count);
	constexpr std::size_t MOST_SECTIONS = 16;
	constexpr std::size_t RELAYS_OF_ONE = 8; ///< On one board
	constexpr std::size_t RELAYS = 32; ///< With the most boards that a box can have: panels.hpp

	struct Limits
	{
		const char *name;
		std::int32_t least, most, first;
	};
	const Limits &limits(Field field);

	/// Who holds the dose, and by what: Field::Regulator
	enum class Holds
	{
		Driver,
		Pressure,
		Shaft,
		Gate
	};

	class Settings
	{
	public:
		Settings();

		std::int32_t operator[](Field field) const { return values[static_cast<std::size_t>(field)]; }
		std::int32_t width_cm(std::size_t section) const { return values[static_cast<std::size_t>(Field::Width1) + section]; }
		std::size_t sections() const { return static_cast<std::size_t>((*this)[Field::Sections]); }

		/// @returns false if the value is out of its limits. The old one stays then
		bool set(Field field, std::int64_t value);

		Holds holds() const { return static_cast<Holds>((*this)[Field::Regulator]); }
		/// Turns a minute of the metering shaft: what the driver allows, and no more than can be counted
		double shaft_most() const;
		/// How many relays the valves need, and whether so many are enough
		std::size_t relays() const;
		/// The relay that turns the regulating valve or the gate to more, if the box has to do that. The next one turns it to less. They come
		/// after those of the sections and the main valve, and begin a pair: on our own board a motor hangs between two outputs of a pair
		std::optional<std::size_t> regulator() const;
		bool possible(std::size_t thereAre = RELAYS) const { return relays() <= thereAre; }

		bool operator==(const Settings &other) const { return values == other.values; }
		bool operator!=(const Settings &other) const { return !(*this == other); }

		/// A line for each, and a sum under them: a memory that lost a bit must not open a wrong valve.
		std::string write() const;
		/// @returns nothing if the text is not whole. A setting that is not in it (from a version before it) is as at first
		static std::optional<Settings> read(const std::string &text);

	private:
		std::size_t switched() const; ///< Relays of the sections and the main valve

		std::array<std::int32_t, FIELDS> values;
	};
}
