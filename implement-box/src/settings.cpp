#include "settings.hpp"

#include "hardware.hpp"

#include <algorithm>
#include <sstream>

namespace box
{
	namespace
	{
		constexpr Limits LIMITS[] = {
#define FIELD(name, least, most, first) { #name, least, most, first },
#include "settings.def"
#undef FIELD
		};

		static_assert(LIMITS[static_cast<std::size_t>(Field::Sections)].most == static_cast<std::int32_t>(MOST_SECTIONS), "settings.def");
		static_assert(static_cast<std::size_t>(Field::Width1) + MOST_SECTIONS == static_cast<std::size_t>(Field::Motor), "a section without a width");

		std::uint32_t sum(const std::string &text)
		{
			std::uint32_t hash = 2166136261U; // FNV-1a
			for (const char c : text)
			{
				hash = (hash ^ static_cast<std::uint8_t>(c)) * 16777619U;
			}
			return hash;
		}
	}

	const Limits &limits(Field field)
	{
		return LIMITS[static_cast<std::size_t>(field)];
	}

	Settings::Settings()
	{
		for (std::size_t i = 0; i < FIELDS; i++)
		{
			values[i] = LIMITS[i].first;
		}
	}

	bool Settings::set(Field field, std::int64_t value)
	{
		const Limits &its = limits(field);
		if ((value < its.least) || (value > its.most))
		{
			return false;
		}
		values[static_cast<std::size_t>(field)] = static_cast<std::int32_t>(value);
		return true;
	}

	std::size_t Settings::relays() const
	{
		const auto pair = regulator();
		return pair.has_value() ? (*pair + 2) : switched();
	}

	std::size_t Settings::switched() const
	{
		return sections() * ((0 != (*this)[Field::Motor]) ? 2 : 1) + static_cast<std::size_t>((*this)[Field::MainValve]);
	}

	std::optional<std::size_t> Settings::regulator() const
	{
		return ((Holds::Pressure == holds()) || (Holds::Gate == holds())) ? std::optional<std::size_t>((switched() + 1) / 2 * 2) : std::nullopt;
	}

	double Settings::shaft_most() const
	{
		return std::min<double>((*this)[Field::ShaftMost], 60 * Impulses::MOST / (*this)[Field::Impulses]);
	}

	std::string Settings::write() const
	{
		std::ostringstream lines;
		for (std::size_t i = 0; i < FIELDS; i++)
		{
			lines << LIMITS[i].name << ' ' << values[i] << '\n';
		}
		const std::string text = lines.str();
		return text + "sum " + std::to_string(sum(text)) + "\n";
	}

	std::optional<Settings> Settings::read(const std::string &text)
	{
		const std::size_t end = text.rfind("sum ");
		if ((std::string::npos == end) || (text.substr(end) != "sum " + std::to_string(sum(text.substr(0, end))) + "\n"))
		{
			return std::nullopt;
		}
		Settings result;
		std::istringstream lines(text.substr(0, end));
		std::string name;
		std::int64_t value = 0;
		while (lines >> name >> value)
		{
			for (std::size_t i = 0; i < FIELDS; i++)
			{
				if ((name == LIMITS[i].name) && !result.set(static_cast<Field>(i), value))
				{
					return std::nullopt;
				}
			}
		}
		return (lines.eof() && result.possible()) ? std::optional<Settings>(result) : std::nullopt;
	}
}
